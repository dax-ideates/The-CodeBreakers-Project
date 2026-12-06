"""Single-request webpage ingestion. Never fetch target or hosted output URLs."""
import hashlib
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, unquote
from uuid import NAMESPACE_URL, uuid5

import anyio
import dotenv
import httpx

ROOT = Path(__file__).resolve().parents[1]
OLOSTEP_URL = "https://api.olostep.com/v1/scrapes"

MAX_BYTES = 2 * 1024 * 1024
MAX_CONTENT = 250_000
SCRAPE_TIMEOUT_SECONDS = 25
ERROR_BODY_LIMIT = 8192
TRACE_STAGES = {
    "connection.connect_tcp": "provider_dns_tcp",
    "connection.start_tls": "provider_tls",
    "http11.send_request_headers": "provider_request_headers",
    "http11.send_request_body": "provider_request_body",
    "http11.receive_response_headers": "provider_response_headers",
}
TARGET_FAILURES = {
    "dns_resolution_failed": ("link_target_dns", "Olostep could not resolve the webpage host. Check the link or choose another supported page."),
    "tls_error": ("link_target_tls", "Olostep could not establish HTTPS with the webpage. Choose another supported page."),
}

DEFAULT_HOSTS = "www.rbi.org.in,rbi.org.in,www.indiacode.nic.in"

class ImportFailure(ValueError):
    def __init__(self, message, status=400, code="link_import_failed"):
        super().__init__(message)
        self.status = status
        self.code = code


def normalize_url(value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\\\s\x00-\x1f]", value):
        raise ImportFailure("Enter a public HTTPS webpage URL.", code="link_invalid_url")
    try:
        p = urlsplit(value)
        host = (p.hostname or "").lower()
        hosts = {h.strip().lower() for h in os.getenv("OLOSTEP_ALLOWED_HOSTS", DEFAULT_HOSTS).split(",") if h.strip()}
        if (len(hosts) > 5 or p.scheme != "https" or host not in hosts or p.username is not None
                or p.password is not None or p.port not in (None, 443) or p.query or p.fragment
                or not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)+", host)
                or host.endswith((".local", ".internal", ".localhost"))):
            raise ValueError()
        path = unquote(p.path).lower()
        if re.search(r"\.pdf(?:$|[/;])", path) or any(part in path.split("/") for part in
                ("login", "signin", "account", "private", "download", "auth")):
            raise ValueError()
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError()
        return urlunsplit(("https", host, p.path or "/", "", ""))
    except (ValueError, TypeError):
        raise ImportFailure("Use an allowed public HTTPS webpage without credentials, query, fragment, private paths or PDF files.", code="link_disallowed_url") from None


@contextmanager
def import_stage(diagnostics, stage):
    diagnostics["stage"] = stage
    started = time.monotonic()
    try:
        yield
    finally:
        diagnostics["timings_ms"][stage] = round((time.monotonic() - started) * 1000)


async def check_public_host(url):
    try:
        addresses = await anyio.getaddrinfo(urlsplit(url).hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ImportFailure("This host does not resolve to public addresses.", code="link_nonpublic_host")
    except OSError:
        raise ImportFailure("ClearClause could not resolve the webpage host. Check the link or try again.",
                            502, code="link_dns_failed") from None


async def read_body(response, limit, diagnostics):
    body = bytearray()
    async for block in response.aiter_raw():
        size = len(body) + len(block)
        diagnostics["provider_body_bytes"] = size
        if size > limit:
            raise ImportFailure("Provider response exceeds the import size limit.", 413, code="link_response_limit")
        body.extend(block)
    return body


async def check_provider_status(response, diagnostics):
    status = response.status_code
    if status == 200:
        return
    if status == 429:
        raise ImportFailure("Olostep rate limit reached. Try again later.", 429, code="link_rate_limit")
    if status in (408, 504):
        raise ImportFailure("Olostep timed out fetching this page. Try again later or choose another supported page.",
                            504, code="link_provider_timeout")
    if 300 <= status < 400:
        raise ImportFailure("Olostep redirected the request. Ask the operator to check the import service.",
                            502, code="link_provider_redirect")
    if status == 401:
        raise ImportFailure("Olostep rejected access. Ask the operator to check the import configuration.",
                            502, code="link_provider_access")
    if status in (400, 502):
        # Read a small error payload only to recognize documented codes. Keep free-form provider text out of logs.
        error_data = None
        with import_stage(diagnostics, "provider_error_body"), anyio.move_on_after(0.5):
            try:
                error_data = json.loads(await read_body(response, ERROR_BODY_LIMIT, diagnostics))
            except (httpx.HTTPError, ValueError, RecursionError):
                pass
        error = error_data.get("error") if isinstance(error_data, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        if isinstance(code, str) and code in TARGET_FAILURES:
            diagnostics["provider_error_code"] = code
            failure_code, message = TARGET_FAILURES[code]
            raise ImportFailure(message, 502, code=failure_code)
    raise ImportFailure("Olostep could not import this page. Try another supported page.",
                        502, code="link_fetch_failed")


async def scrape_page(url, diagnostics):
    key = os.getenv("OLOSTEP_API_KEY", "").strip()
    if not key:
        raise ImportFailure("Link import is unavailable. Ask the operator to check its configuration.", 503, code="link_unavailable")

    trace_started = {}

    async def trace(event, _info):
        name, _, state = event.rpartition(".")
        stage = TRACE_STAGES.get(name)
        if stage is None:
            return
        if state == "started":
            diagnostics["stage"] = stage
            trace_started[stage] = time.monotonic()
        elif stage in trace_started:
            diagnostics["timings_ms"][stage] = round((time.monotonic() - trace_started.pop(stage)) * 1000)

    try:
        # Socket inactivity timeouts alone do not cap the combined DNS, connect and streaming time.
        with anyio.fail_after(SCRAPE_TIMEOUT_SECONDS):
            with import_stage(diagnostics, "target_dns"):
                await check_public_host(url)
            # Match the system trust used by HTTPSConnection, including locally trusted Windows roots.
            async with httpx.AsyncClient(
                verify=ssl.create_default_context(), timeout=SCRAPE_TIMEOUT_SECONDS,
                follow_redirects=False, trust_env=False,
            ) as client:
                diagnostics["stage"] = "provider_response_headers"
                async with client.stream(
                    "POST", OLOSTEP_URL,
                    json={"url_to_scrape": url, "formats": ["markdown"]},
                    headers={"Authorization": "Bearer " + key, "Accept": "application/json", "Accept-Encoding": "identity"},
                    extensions={"trace": trace},
                ) as response:
                    diagnostics["provider_status"] = response.status_code
                    content_type = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
                    diagnostics["provider_json"] = content_type == "application/json"
                    await check_provider_status(response, diagnostics)
                    with import_stage(diagnostics, "provider_response_body"):
                        if not diagnostics["provider_json"] or response.headers.get("Content-Encoding", "identity").lower() != "identity":
                            raise ImportFailure("Olostep sent an unexpected response format. Try again later.",
                                                502, code="link_invalid_response")
                        body = await read_body(response, MAX_BYTES, diagnostics)
    except (TimeoutError, httpx.TimeoutException) as exc:
        stage = diagnostics["stage"]
        if stage == "target_dns":
            message = "ClearClause timed out resolving the webpage host. Check the link or try again."
        elif isinstance(exc, httpx.ConnectTimeout) or stage in ("provider_dns_tcp", "provider_tls"):
            message = "ClearClause timed out connecting to Olostep. Try again shortly."
        else:
            message = "ClearClause stopped waiting for Olostep. Try again or choose a lighter supported page."
        raise ImportFailure(message, 504, code="link_local_timeout") from None
    except httpx.ConnectError as exc:
        cause = exc.__cause__
        while cause is not None:
            if isinstance(cause, ssl.SSLCertVerificationError):
                diagnostics["provider_tls_verify_code"] = getattr(cause, "verify_code", None)
                raise ImportFailure("ClearClause could not verify Olostep's certificate. Ask the operator to check the connection.",
                                    502, code="link_provider_tls") from None
            if isinstance(cause, socket.gaierror):
                raise ImportFailure("ClearClause could not resolve the Olostep service. Try again shortly.",
                                    502, code="link_provider_dns") from None
            cause = cause.__cause__
        raise ImportFailure("ClearClause could not connect to Olostep. Try again shortly.",
                            502, code="link_provider_connection") from None
    except httpx.TransportError:
        raise ImportFailure("ClearClause lost its connection to Olostep. Try again shortly.",
                            502, code="link_provider_transport") from None

    with import_stage(diagnostics, "parse"):
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            raise ImportFailure("Olostep returned invalid page data. Try again later.",
                                502, code="link_invalid_response") from None
        return parse_page(data, url, diagnostics)


def parse_page(data, url, diagnostics=None):
    if not isinstance(data, dict) or not isinstance(data.get("result"), dict):
        raise ImportFailure("Olostep returned no usable page.", 502, code="link_no_page")
    result = data["result"]
    metadata = result.get("page_metadata")
    status = metadata.get("status_code") if isinstance(metadata, dict) else None
    if type(status) is int:
        if diagnostics is not None:
            diagnostics["target_status"] = status
        if 300 <= status < 400:
            raise ImportFailure("The webpage redirected. Use its final URL from a supported site.",
                                502, code="link_redirected")
    if type(status) is not int or status != 200:
        raise ImportFailure("The webpage is unavailable or blocked.", 502, code="link_unavailable_page")
    # Olostep performs the fetch. Reject any reported redirect or changed destination.
    for obj in (data, result, metadata):
        if obj.get("redirected") or obj.get("redirect_chain"):
            raise ImportFailure("The webpage redirected. Use its final URL from a supported site.",
                                502, code="link_redirected")
        for name in ("url_to_scrape", "url", "final_url", "redirected_url", "canonical_url"):
            if not obj.get(name):
                continue
            try:
                if normalize_url(obj[name]) == url:
                    continue
            except ImportFailure:
                pass
            raise ImportFailure("The webpage reported an unexpected destination. Check the link.",
                                502, code="link_redirected")
    if "pdf" in str(metadata.get("content_type", "")).lower():
        raise ImportFailure("Direct PDF links are unsupported; use Upload PDF.", code="link_pdf_link")
    text = result.get("markdown_content")
    if not isinstance(text, str) or not text.strip():
        raise ImportFailure("The webpage returned empty content.", 422, code="link_empty")
    if len(text) > MAX_CONTENT:
        raise ImportFailure("Webpage content exceeds the import size limit.", 413, code="link_size_limit")
    # HTML is never indexed or rendered; markdown is evidence only.
    text = re.sub(r"<[^>]*>", "", text).strip()
    if not text:
        raise ImportFailure("The webpage returned empty content.", 422, code="link_empty")
    title = str(metadata.get("title") or urlsplit(url).hostname)[:300]
    return text, title


async def index_webpage(url, diagnostics):
    with import_stage(diagnostics, "validation"):
        dotenv.load_dotenv(ROOT / ".env", override=False)
        url = normalize_url(url)
    text, title = await scrape_page(url, diagnostics)
    with import_stage(diagnostics, "index"):
        return await anyio.to_thread.run_sync(build_web_index, url, text, title)


def build_web_index(url, text, title):
    digest = hashlib.sha256((url + "\0" + text).encode()).hexdigest()
    document_id = str(uuid5(NAMESPACE_URL, "clearclause:web:" + digest))
    from .ingest import chunk_text
    chunks = []
    heading = ""
    section = []
    def flush():
        for part in chunk_text("\n".join(section)):
            chunks.append({"text": part, "source": url, "source_type": "web", "source_url": url,
                           "title": title, "heading": heading, "chunk_index": len(chunks)})
    for line in text.splitlines():
        if re.match(r"^#{1,6}\s+", line):
            flush()
            section = []
            heading = re.sub(r"^#+\s+", "", line)[:300]
        section.append(line)
    flush()
    if not chunks:
        raise ImportFailure("The webpage returned empty content.", 422, code="link_empty")
    from .store import generate_embeddings, store_chunks
    store_chunks(chunks, generate_embeddings(chunks), document_id=document_id)
    return document_id, len(chunks), title, url
