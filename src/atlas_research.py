"""Opt-in public topic research; only fixed public vocabulary leaves the app."""

import json
import os
import re
from time import time
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import Field

from . import visualization
from .atlas_provider import AtlasError
from .conversations import _atomic_write, _history_lock
from .visualization_models import AtlasRequest, Contract, Label

TOPICS = {
    "tenancy": "Tenancy and deposits",
    "employment": "Employment protections",
    "notice": "Notices and deadlines",
    "finance": "Payments and fees",
    "privacy": "Privacy and records",
    "appeals": "Appeals and dispute resolution",
    "compliance": "Regulatory duties and penalties",
}
PUBLIC_QUESTIONS = {
    "tenancy": "What should a renter check about holding, deductions, or return of a security deposit?",
    "employment": "What workplace protections should a worker check, and where can they find official guidance?",
    "notice": "How can a reader verify a notice requirement, its deadline, and what starts the clock?",
    "finance": "How can a reader check what fees are allowed or disclosed and when payment is due?",
    "privacy": "How can a reader check their options for access to or correction of records?",
    "appeals": "Where can a reader find the official review or appeal process and its deadlines?",
    "compliance": "How can a reader identify the relevant regulator, obligations, and any official penalty guidance?",
}
JURISDICTIONS = {
    "india": "India",
    "odisha": "Odisha, India",
    "delhi": "Delhi, India",
    "maharashtra": "Maharashtra, India",
    "tamil-nadu": "Tamil Nadu, India",
    "karnataka": "Karnataka, India",
}


class ResearchRequest(AtlasRequest):
    topic: Literal["tenancy", "employment", "notice", "finance", "privacy", "appeals", "compliance"]
    jurisdiction: Literal["india", "odisha", "delhi", "maharashtra", "tamil-nadu", "karnataka"]


class PublicFinding(Contract):
    heading: Label
    answer: str = Field(min_length=30, max_length=650)
    source_url: str = Field(max_length=1500)


class PublicResearch(Contract):
    topic: Label
    jurisdiction: Label
    ideas: list[Label] = Field(max_length=3)
    findings: list[PublicFinding] = Field(min_length=1, max_length=3)
    sources: list[str] = Field(max_length=5)


class ResearchCache(Contract):
    timestamp: float
    result: PublicResearch | None = None


def _public_link(value):
    if not isinstance(value, str) or len(value) > 1500 or re.search(r"[\\\s\x00-\x1f]", value):
        return False
    try:
        uri = urlsplit(value)
        return (uri.scheme == "https" and uri.username is None and uri.password is None
                and uri.port in (None, 443)
                and bool(re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", uri.hostname or ""))
                and not uri.hostname.endswith((".local", ".internal", ".localhost")))
    except ValueError:
        return False


def _answers(key, topic_id, jurisdiction):
    topic = TOPICS[topic_id]
    task = (f"Public legal research topic: {topic}. Jurisdiction: {jurisdiction}. "
            f"Reader question: {PUBLIC_QUESTIONS[topic_id]} "
            "Answer the question directly with up to three distinct, practical findings, "
            "not just topic names or directions to visit a website. In each finding, "
            "give a short heading and two or three plain-language sentences explaining the "
            "rule or official process and any important conditions. Use current official "
            "public sources. Provide one exact URL you actually used per finding as source_url. "
            "Distinguish state from national guidance and a proposal from an effective rule. "
            "Do not guess deadlines or advise on individual cases. If you cannot substantiate "
            "any findings from a source, return an empty findings array. No Markdown.")
    try:
        with httpx.stream(
            "POST", "https://api.olostep.com/v1/answers", timeout=32,
            headers={"Authorization": f"Bearer {key}"},
            json={"task": task, "json_format": {"findings": [{"heading": "", "answer": "", "source_url": ""}]}},
        ) as response:
            if response.status_code == 429:
                raise AtlasError(429, "Olostep rate limit reached. Try again later.")
            response.raise_for_status()
            body = bytearray()
            for block in response.iter_bytes(chunk_size=8192):
                body.extend(block)
                if len(body) > 256_000:
                    raise ValueError("Answer exceeded size limit")
        answer = json.loads(body)["result"]
        entries = json.loads(answer["json_content"])["findings"]
        sources = answer["sources"]
        if not isinstance(sources, list) or not isinstance(entries, list):
            raise ValueError("Invalid public research")
        reported_sources = {url for url in sources if _public_link(url)}
        findings = []
        seen = set()
        for item in entries[:12]:
            try:
                finding = PublicFinding.model_validate(item)
            except ValueError:
                continue
            label = finding.heading.casefold()
            if (finding.source_url not in reported_sources or label in seen
                    or label == "not_found" or finding.answer.upper() == "NOT_FOUND"):
                continue
            seen.add(label)
            findings.append(finding)
            if len(findings) == 3:
                break
        if not findings:
            raise ValueError("No findings with reported public sources")
        links = list(dict.fromkeys(finding.source_url for finding in findings))
        return PublicResearch(topic=topic, jurisdiction=jurisdiction,
                              ideas=[finding.heading for finding in findings],
                              findings=findings, sources=links)
    except httpx.TimeoutException:
        raise AtlasError(504, "Public research timed out. Your Atlas is still available.") from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise AtlasError(502, "Olostep did not return an answer with usable public sources.") from None


def _reserve_daily_request(directory, document_id, now):
    path = directory / f"{document_id}-budget.json"
    day = int(now // 86400)
    with _history_lock(path):
        try:
            budget = json.loads(path.read_text(encoding="utf-8"))
            attempts = int(budget["attempts"]) if budget["day"] == day else 0
        except FileNotFoundError:
            attempts = 0
        if attempts >= 3:
            raise AtlasError(429, "This document has reached its daily public research limit.")
        _atomic_write(path, {"day": day, "attempts": attempts + 1})


def research(request):
    visualization.authorize(request)
    directory = visualization.CACHE_DIR / "public-research"
    path = directory / f"v2-{request.topic}-{request.jurisdiction}.json"
    with _history_lock(path):
        now = time()
        try:
            cache = ResearchCache.model_validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            cache = None
        if cache and cache.result and now - cache.timestamp < 86400:
            return cache.result
        if cache and now - cache.timestamp < 120:
            raise AtlasError(429, "Please wait before retrying this public research topic.")
        key = os.getenv("OLOSTEP_API_KEY", "").strip()
        if not key:
            raise AtlasError(503, "Public research is unavailable without a server Olostep key.")
        _reserve_daily_request(directory, request.document_id, now)
        _atomic_write(path, {"timestamp": now})
        result = _answers(key, request.topic, JURISDICTIONS[request.jurisdiction])
        _atomic_write(path, ResearchCache(timestamp=now, result=result).model_dump(mode="json"))
        return result
