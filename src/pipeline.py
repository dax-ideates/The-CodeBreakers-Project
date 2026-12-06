"""Turn orchestration for ClearClause's document-grounded backend."""

from threading import Lock
from collections import OrderedDict
from time import perf_counter

import hashlib
import json
import logging
import re
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from . import LLM
from .citations import resolve_citations, validate_citations
from .context_builder import build_context
from .conversations import ACCEPTED_STATUSES, HistoryError, _append_history, _locked_history, _uuid
from .prompts import (HISTORY_RECALL_INSTRUCTIONS, REWRITE_INSTRUCTIONS, build_history_recall_prompt,
                      build_prompt, build_rewrite_prompt)

logger = logging.getLogger(__name__)
_FOLLOW_UP = re.compile(
    r"\b(?:it|its|they|them|their|the former|the latter|mentioned earlier)\b"
    r"|\b(?:this|that)(?:\W*$|\s+(?:clause|term|obligation|condition|period)\b)"
    r"|^(?:and\b|what about\b|why\W*$|how so\b|please explain\W*$)"
    r"|\b(?:the first one|the second one|the first thing|the second thing|for each|I mentioned)\b"
    r"|(?:इसके|उसके|इसका|उसका|इसे|उसे)",
    re.IGNORECASE,
)

# Closed routes: a failed PDF search is not permission to answer arbitrary questions.
_RECALL_ONLY = re.compile(
    r"(?:what|which) (?:did i (?:ask|say|mention)(?: (?:earlier|before|first|last|about))?"
    r"|(?:was|were) (?:the )?(?:one|two|three|first|second|last)? ?"
    r"(?:things?|items?|terms?|questions?|examples?|options?) (?:i|we) "
    r"(?:mentioned|named|listed|asked about|asked to disclose|discussed)"
    r"(?:,? (?:earlier|before|first|last|in order|in the order i mentioned them))?)"
    r"\s*\??",
    re.IGNORECASE,
)
_RECALL_IF_UNSUPPORTED = re.compile(
    r"(?:what|which) was (?:the )?(?:first|second|last) one(?: again)?\s*\??",
    re.IGNORECASE,
)
_MARKDOWN_PUNCTUATION = re.compile(r"([\\\x60*_\[\]<>!~|])")
_MESSAGES = {
    "en": {
        "no_evidence": "No usable excerpts are available for this document.",
        "insufficient_evidence": "I can't answer that from this document.",
        "history_recalled": "From your earlier message:",
        "needs_clarification": "Which clause, obligation, or party are you referring to?",
    },
    "hi": {
        "no_evidence": "इस दस्तावेज़ से कोई उपयोगी अंश उपलब्ध नहीं है।",
        "insufficient_evidence": "मिले हुए अंशों से इस सवाल का जवाब नहीं दिया जा सकता।",
        "needs_clarification": "आप किस धारा, दायित्व या पक्ष की बात कर रहे हैं?",
    },
}
_MAX_PROMPT_CHARS = 32000


class HistoryWriteError(HistoryError):
    """Generation succeeded but the completed turn could not be saved."""

    def __init__(self, result, pending_messages):
        super().__init__("The answer was generated, but the conversation could not be saved.")
        self.result = {**result, "history_saved": False}
        self.pending_messages = pending_messages


def _pdf_path(pdf_path):
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() != ".pdf":
        raise ValueError("The document must be a PDF")
    return path


def document_id_for_pdf(pdf_path) -> str:
    """Return the stable document ID used in the index and conversation record."""
    with _pdf_path(pdf_path).open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return str(uuid5(NAMESPACE_URL, f"clearclause:pdf:sha256:{digest}"))


# Reuse only indexes completed by this process with its loaded encoder and
# chunker. A process restart deliberately invalidates every readiness record.
_index_locks = [Lock() for _ in range(32)]
_ready = OrderedDict()
_ready_lock = Lock()


def index_document(pdf_path, *, timeline=None, metrics=None, on_build=None):
    from .ingest import create_chunks, extract_pdf
    from .timeline import scan_dates

    started = perf_counter()
    path = _pdf_path(pdf_path)
    document_id = document_id_for_pdf(path)
    with _index_locks[int(document_id[:8], 16) % len(_index_locks)]:
        skipped = {} if timeline is not None else None
        pages = extract_pdf(path, strict=True, skipped_pages=skipped)
        chunks = create_chunks(pages)
        if not chunks:
            raise ValueError("The PDF contains no extractable text")
        if timeline is not None:
            timeline.update(scan_dates(pages))
            if skipped:
                timeline["skipped_pages"] = skipped
        indexed_at = perf_counter()
        if on_build:
            on_build()
        from .store import collection, generate_embeddings, store_chunks

        cache_key = (id(collection), document_id)
        with _ready_lock:
            ready = _ready.get(cache_key) is collection
        expected = {f"{document_id}:p{chunk['page']}:c{chunk['chunk_index']}": chunk["text"]
                    for chunk in chunks}
        stored = collection.get(where={"document_id": document_id}, include=["documents"] if ready else [])
        reused = ready and dict(zip(stored["ids"], stored["documents"])) == expected
        if not reused:
            with _ready_lock:
                _ready.pop(cache_key, None)
            store_chunks(chunks, generate_embeddings(chunks), document_id=document_id)
            if obsolete := set(stored["ids"]) - expected.keys():
                collection.delete(ids=list(obsolete))
            with _ready_lock:
                _ready[cache_key] = collection
                if len(_ready) > 512:
                    _ready.popitem(last=False)
        if metrics is not None:
            metrics.update(read_ms=round((indexed_at - started) * 1000, 2),
                           index_ms=round((perf_counter() - indexed_at) * 1000, 2), reused=reused)
        return len(chunks)


def _status_message(status, language):
    language = language.casefold().replace("_", "-")
    if language in {"hindi", "हिंदी", "हिन्दी"} or language.split("-")[0] == "hi":
        return _MESSAGES["hi"].get(status, "आपके पिछले संदेश से:")
    return _MESSAGES["en"][status]


def _status_result(status, language):
    return {"answer": _status_message(status, language), "citations": {},
            "validation": validate_citations("", {}), "status": status}


def _retrieval_query(query, history, rewrite, live_generation):
    last_status = history[-1].get("status") if history else None
    if not history or (last_status != "needs_clarification" and not _FOLLOW_UP.search(query)):
        return query
    if rewrite is not None or live_generation:
        prompt = build_rewrite_prompt(query, history)
        rewritten = rewrite(prompt) if rewrite else LLM._generate(prompt, REWRITE_INSTRUCTIONS)
        if isinstance(rewritten, str) and 0 < len(rewritten.strip()) <= 4000:
            return rewritten.strip()
    # Keep mock generation independent of Gemini. Combine the latest useful
    # user question with this turn, without copying past assistant claims.
    previous = history[-2]["content"]
    return f"{previous}\n{query}"


def _recall_history(query, language, history, generate):
    # Only earlier user turns from the already authorized conversation. Never use
    # prior model answers as a factual source.
    messages = [item["content"] for item in history if item["role"] == "user"]
    if not messages:
        return _status_result("needs_clarification", language)
    prompt = build_history_recall_prompt(query, language, messages)
    response = (generate(prompt) if generate is not None
                else LLM._generate(prompt, HISTORY_RECALL_INSTRUCTIONS))
    if not isinstance(response, str) or len(response) > 2200:
        return _status_result("needs_clarification", language)
    if response.strip() == "INSUFFICIENT_EVIDENCE":
        return _status_result("insufficient_evidence", language)
    try:
        data = json.loads(response)
        if not isinstance(data, dict) or set(data) != {"message", "quotes"}:
            raise ValueError
        index, quotes = data["message"], data["quotes"]
        if (type(index) is not int or not 1 <= index <= len(messages)
                or not isinstance(quotes, list) or not 1 <= len(quotes) <= 5):
            raise ValueError
        offset = 0
        for quote in quotes:
            if not isinstance(quote, str) or not 1 <= len(quote.strip()) <= 300 or "[S" in quote:
                raise ValueError
            start = messages[index - 1].find(quote, offset)
            if start < 0:
                raise ValueError
            offset = start + len(quote)
    except (ValueError, RecursionError):
        return _status_result("needs_clarification", language)
    # Construct a labeled answer ourselves. The provider cannot add a legal claim.
    escaped = [_MARKDOWN_PUNCTUATION.sub(r"\\\1", " ".join(quote.split())) for quote in quotes]
    result = _status_result("history_recalled", language)
    result["answer"] += "\n\n" + "\n".join(f"- “{quote}”" for quote in escaped)
    return result


def _generate_answer(query, language, top_k, document_id, retrieval, generate, history,
                     rewrite, regenerate_citations):
    if _RECALL_ONLY.fullmatch(query):
        return _recall_history(query, language, history, generate)
    fallback = bool(history and _RECALL_IF_UNSUPPORTED.fullmatch(query))
    from .retriever import hybrid_search, keyword_search, reranked_search, semantic_search

    search = {"semantic": semantic_search, "keyword": keyword_search,
              "hybrid": hybrid_search, "reranked": reranked_search}[retrieval]
    search_query = _retrieval_query(query, history, rewrite, generate is None)
    if search_query == "CLARIFICATION_NEEDED" and search_query != query:
        return _status_result("needs_clarification", language)
    if document_id is None:
        results = search(search_query, top_k=top_k)
    else:
        results = search(search_query, top_k=top_k, document_id=document_id)
        # Defense in depth if a future retriever accidentally drops its filter.
        results = [row for row in results if row["metadata"].get("document_id") == document_id]

    empty_prompt = build_prompt(query, "", language, history=history)
    while history and len(empty_prompt) > _MAX_PROMPT_CHARS - 6000:
        history = history[2:]
        empty_prompt = build_prompt(query, "", language, history=history)
    built = build_context(results, max_chars=min(12000, _MAX_PROMPT_CHARS - len(empty_prompt)))
    citation_map = built["citations"]
    if not citation_map:
        if fallback:
            return _recall_history(query, language, history, generate)
        return _status_result("no_evidence", language)

    generate_document = LLM.call_gemini if generate is None else generate
    for attempt in range(2 if regenerate_citations else 1):
        prompt = build_prompt(query, built["context"], language, history=history,
                              citation_retry=bool(attempt))
        answer = generate_document(prompt)
        if not isinstance(answer, str) or not answer.strip():
            raise LLM.LLMEmptyResponseError("Gemini returned no usable answer.")
        answer = answer.strip()
        if answer == "INSUFFICIENT_EVIDENCE":
            if fallback:
                return _recall_history(query, language, history, generate)
            return _status_result("insufficient_evidence", language)
        if answer == "CLARIFICATION_NEEDED":
            return _status_result("needs_clarification", language)
        validation = validate_citations(answer, citation_map)
        if validation["is_valid"]:
            break

    if not validation["is_valid"]:
        status = "invalid_citations"
    elif not validation["has_citations"]:
        status = "uncited"
    else:
        status = "citations_resolved"
    logger.info("ClearClause answer status=%s regenerated=%s", status, bool(attempt))
    return {"answer": answer, "citations": resolve_citations(answer, citation_map),
            "validation": validation, "status": status}


def _replay(history, request_id, options):
    for user, assistant in zip(history["messages"][::2], history["messages"][1::2]):
        if user.get("request_id") == request_id:
            if user.get("request_options") != options:
                raise ValueError("request_id was already used with different inputs")
            return {"answer": assistant["content"], "citations": assistant["citations"],
                    "validation": assistant["validation"], "status": assistant["status"],
                    "message_id": assistant["message_id"]}
    return None


def answer_question(
    query, language="English", top_k=5, *, pdf_path=None, retrieval="reranked",
    generate=None, document_id=None, conversation_id=None, user_id=None, request_id=None,
    rewrite=None, regenerate_citations=True,
):
    """Answer from scoped evidence and append an accepted turn when a conversation is supplied.

    Trusted server callers must verify document ownership before calling with user_id.
    Supply generate(prompt) and optionally rewrite(prompt) for offline testing.
    Reuse request_id (a UUID) to return the same committed turn after a client retry.
    """
    if not isinstance(query, str) or not query.strip() or len(query) > 4000:
        raise ValueError("Query must contain 1 to 4000 characters")
    if not isinstance(language, str) or not language.strip() or len(language) > 100:
        raise ValueError("Language must contain 1 to 100 characters")
    if type(top_k) is not int or top_k < 1:
        raise ValueError("top_k must be a positive integer")
    if retrieval not in ("semantic", "keyword", "hybrid", "reranked"):
        raise ValueError("Unknown retrieval mode")
    if document_id is not None and (not isinstance(document_id, str) or not document_id.strip()):
        raise ValueError("document_id must be a nonblank string")
    if user_id is not None and (conversation_id is None or pdf_path is not None):
        raise ValueError("Shared mode requires a conversation tied to an authorized indexed document")
    if pdf_path is not None:
        pdf_document_id = document_id_for_pdf(pdf_path)
        if document_id is not None and document_id != pdf_document_id:
            raise ValueError("The PDF does not match document_id")
        document_id = pdf_document_id
    query, language = query.strip(), language.strip()

    if conversation_id is None:
        if request_id is not None:
            raise ValueError("request_id requires a conversation")
        if pdf_path is not None:
            index_document(pdf_path)
        return _generate_answer(query, language, top_k, document_id, retrieval, generate, [],
                                rewrite, regenerate_citations)

    conversation_id = _uuid(conversation_id)
    request_id = _uuid(request_id) if request_id is not None else str(uuid4())
    options = {"query": query, "language": language, "top_k": top_k, "retrieval": retrieval,
               "regenerate_citations": bool(regenerate_citations)}
    with _locked_history(conversation_id, document_id=document_id, user_id=user_id) as (path, history):
        existing = _replay(history, request_id, options)
        identifiers = {"conversation_id": conversation_id, "request_id": request_id}
        if existing is not None:
            return {**existing, **identifiers, "history_saved": True}

        if pdf_path is not None:
            index_document(pdf_path)
        max_messages, max_chars = LLM._history_limits()
        recent = LLM.select_recent_history(history["messages"], max_messages=max_messages, max_chars=max_chars)
        result = _generate_answer(query, language, top_k, history["document_id"], retrieval, generate,
                                  recent, rewrite, regenerate_citations)
        result.update(identifiers)
        if result["status"] not in ACCEPTED_STATUSES:
            return {**result, "message_id": None, "history_saved": False}

        message_id = str(uuid4())
        result["message_id"] = message_id
        messages = [
            {"role": "user", "message_id": str(uuid4()), "content": query,
             "request_id": request_id, "request_options": options},
            {"role": "assistant", "message_id": message_id, "content": result["answer"],
             "citations": result["citations"], "validation": result["validation"],
             "status": result["status"]},
        ]
        try:
            _append_history(path, history, messages)
        except HistoryError:
            raise HistoryWriteError(result, messages) from None
        return {**result, "history_saved": True}
