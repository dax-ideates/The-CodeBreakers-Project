"""Single-request webpage ingestion. Never fetch target or hosted output URLs."""
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import time
from urllib.parse import urlsplit, urlunsplit, unquote
from uuid import NAMESPACE_URL, uuid5

MAX_BYTES = 2 * 1024 * 1024
MAX_CONTENT = 250_000
TIMEOUT = 25
DEFAULT_HOSTS = "www.rbi.org.in,rbi.org.in,www.indiacode.nic.in"

class ImportFailure(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def normalize_url(value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\\\s\x00-\x1f]", value):
        raise ImportFailure("Enter a public HTTPS webpage URL.")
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
        raise ImportFailure("Use an allowed public HTTPS webpage without credentials, query, fragment, private paths or PDF files.") from None


def check_public_host(url):
    try:
        addresses = socket.getaddrinfo(urlsplit(url).hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ImportFailure("This host does not resolve to public addresses.")
    except OSError:
        raise ImportFailure("The webpage host is unavailable.", 502) from None


def scrape_page(url):
    from dotenv import load_dotenv
    from pathlib import Path
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    key = os.getenv("OLOSTEP_API_KEY", "").strip()
    if not key:
        raise ImportFailure("Set server-only OLOSTEP_API_KEY before importing webpages.", 503)
    check_public_host(url)
    started = time.monotonic()
    connection = http.client.HTTPSConnection("api.olostep.com", timeout=TIMEOUT)
    try:
        connection.request("POST", "/v1/scrapes", json.dumps({"url_to_scrape": url, "formats": ["markdown"]}),
                           {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status == 429:
            raise ImportFailure("Olostep rate limit reached. Try again later.", 429)
        if response.status in (408, 504):
            raise ImportFailure("Webpage import timed out.", 504)
        if response.status != 200:
            raise ImportFailure("Olostep could not import this page; it may be unavailable or blocked.", 502)
        body = bytearray()
        while True:
            remaining = TIMEOUT - (time.monotonic() - started)
            if remaining <= 0:
                raise TimeoutError()
            if connection.sock:
                connection.sock.settimeout(remaining)
            block = response.read1(min(65536, MAX_BYTES + 1 - len(body)))
            if not block:
                break
            body.extend(block)
            if len(body) > MAX_BYTES:
                raise ImportFailure("Provider response exceeds the import size limit.", 413)
        data = json.loads(body)
    except (TimeoutError, socket.timeout):
        raise ImportFailure("Webpage import timed out.", 504) from None
    except (OSError, http.client.HTTPException, ValueError) as exc:
        if isinstance(exc, ImportFailure):
            raise
        raise ImportFailure("Olostep returned an unavailable or invalid response.", 502) from None
    finally:
        connection.close()
    return parse_page(data, url)


def parse_page(data, url):
    if not isinstance(data, dict) or not isinstance(data.get("result"), dict):
        raise ImportFailure("Olostep returned no usable page.", 502)
    result = data["result"]
    metadata = result.get("page_metadata") or {}
    if not isinstance(metadata, dict) or metadata.get("status_code") != 200:
        raise ImportFailure("The webpage is unavailable or blocked.", 502)
    # Reject any reported redirect/canonical destination change rather than trusting it.
    for obj in (data, result, metadata):
        for name in ("url_to_scrape", "url", "final_url", "redirected_url", "canonical_url"):
            if obj.get(name) and normalize_url(obj[name]) != url:
                raise ImportFailure("The webpage reported an unexpected destination.", 502)
    if "pdf" in str(metadata.get("content_type", "")).lower():
        raise ImportFailure("Direct PDF links are unsupported; use Upload PDF.")
    text = result.get("markdown_content")
    if not isinstance(text, str) or not text.strip():
        raise ImportFailure("The webpage returned empty content.", 422)
    if len(text) > MAX_CONTENT:
        raise ImportFailure("Webpage content exceeds the import size limit.", 413)
    # HTML is never indexed or rendered; markdown is evidence only.
    text = re.sub(r"<[^>]*>", "", text).strip()
    if not text:
        raise ImportFailure("The webpage returned empty content.", 422)
    title = str(metadata.get("title") or urlsplit(url).hostname)[:300]
    return text, title


def index_webpage(url):
    from dotenv import load_dotenv
    from pathlib import Path
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    url = normalize_url(url)
    text, title = scrape_page(url)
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
        raise ImportFailure("The webpage returned empty content.", 422)
    from .store import generate_embeddings, store_chunks
    store_chunks(chunks, generate_embeddings(chunks), document_id=document_id)
    return document_id, len(chunks), title, url
