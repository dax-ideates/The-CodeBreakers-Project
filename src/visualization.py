"""Plan and expand a bounded, document-scoped Atlas graph."""

import hashlib
import json
import logging
import os
import re
from itertools import zip_longest

from pydantic import Field, ValidationError

from .atlas_provider import (AtlasError, FORMAT_ERRORS, generate_json, atlas_settings,
                             request_budget, serialized_size)
from .context_builder import build_context
from .conversations import HistoryAccessError, HistoryError, ROOT, _atomic_write, _history_lock, load_history
from .prompts_atlas import COMPACT_INSTRUCTIONS, ATLAS_INSTRUCTIONS, ATLAS_OVERVIEW, atlas_branch_task
from .visualization_models import (
    MAX_NODES, AtlasEdge, AtlasGraph, AtlasNode, AtlasResult, BranchDraft, Contract,
    Coverage, EvidenceReference, ExpandRequest, InitialDraft, SourceCitation, TopicDetail,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 3
# Preserve the existing cache key and request budget across schema changes.
CACHE_KEY_VERSION = 2
CACHE_DIR = ROOT / "data" / "visualizations"
OVERVIEW_CHARS = 21_000
BRANCH_CHARS = 12_000
TOPIC_SIGNALS = re.compile(
    r"\b(?:section|article|clause|means|shall|must|right|duty|fee|payment|except|unless|"
    r"notice|effective|renewal|liability|penalty|termination|appeal|schedule)\b", re.I,
)
HEADING = re.compile(r"^\s*(?:chapter|part|section|article|schedule|clause|\d+\.)\s*\w", re.I)
SECTION_REF = re.compile(r"\b(?:sections?|articles?|clauses?|rules?)\s+(\d+[\w.-]{0,12})", re.I)
NUMERIC_FACT = re.compile(r"\d+(?:[.,]\d+)*")
DURATION = re.compile(
    r"\b\d+(?:[.,]\d+)*\s+(?:(?:calendar|working|business)\s+)?"
    r"(?:day|week|month|year|hour)s?\b", re.I,
)


class CacheState(Contract):
    legacy_graph: bool = False
    attempts: int = Field(default=0, ge=0)
    graph: AtlasGraph | None = None
    seen: list[str] = Field(default_factory=list)


def authorize(request):
    load_history(str(request.conversation_id), document_id=str(request.document_id))


def _indexed_chunks(document_id):
    from .store import collection

    result = collection.get(where={"document_id": document_id}, include=["documents", "metadatas"])
    return sorted([
        {"id": chunk_id, "text": text, "metadata": metadata}
        for chunk_id, text, metadata in zip(
            result["ids"], result["documents"], result["metadatas"], strict=True
        )
        if text and text.strip() and metadata and metadata.get("document_id") == document_id
    ], key=lambda row: (row["metadata"].get("page", 0),
                        row["metadata"].get("chunk_index", 0), row["id"]))


def _representative(chunks):
    # Reserve an anchor in each contiguous source region. Then take legal
    # headings and varied signals in round-robin order across regions.
    count = min(12, (len(chunks) + 4) // 5)
    sections = []
    for index in range(count):
        region = chunks[index * len(chunks) // count:(index + 1) * len(chunks) // count]
        ranked = sorted(region[1:], key=lambda row: (
            not (row["metadata"].get("heading") or HEADING.match(row["text"])),
            -len(set(TOPIC_SIGNALS.findall(row["text"].casefold()))),
            row["metadata"].get("chunk_index", 0),
        ))
        sections.append([region[0], *ranked])
    return [row for group in zip_longest(*sections) for row in group if row is not None]


def _branch_context(chunks, graph, node):
    from .retriever import hybrid_search

    by_id = {row["id"]: row for row in chunks}
    by_node = {item.id: item for item in graph.nodes}
    ancestry = [node.label]
    cursor = node
    while cursor.parent_id and cursor.parent_id != graph.root_id:
        cursor = by_node[cursor.parent_id]
        ancestry.insert(0, cursor.label)
    query = " ".join([*ancestry, node.description, node.clause or ""])
    original = [by_id[source.chunk_id] for source in node.citations if source.chunk_id in by_id]
    refs = set(SECTION_REF.findall(query + " " + " ".join(source.excerpt for source in node.citations)))
    referenced = [
        row for row in chunks
        if refs & set(SECTION_REF.findall(row["text"][:170]))
        or any(re.match(r"^\s*" + re.escape(ref) + r"\s*[.)]", row["text"]) for ref in refs)
    ][:6]
    ranked = hybrid_search(query, top_k=16, document_id=str(graph.document_id))
    scoped = [by_id[row["id"]] for row in ranked if row["id"] in by_id
              and row["metadata"].get("document_id") == str(graph.document_id)]
    return [*original, *referenced, *scoped], ancestry


def _stable_id(prefix, *parts):
    digest = hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()
    return f"{prefix}-{digest[:22]}"


def _cache_path(request, chunks):
    fingerprint = hashlib.sha256()
    for row in chunks:
        metadata = row["metadata"]
        fingerprint.update(json.dumps([row["id"], row["text"], metadata.get("page"),
                                       metadata.get("heading"), metadata.get("source_url")]).encode())
    return CACHE_DIR / f"{_stable_id('atlas', str(request.document_id), request.language,
                                      CACHE_KEY_VERSION, fingerprint.hexdigest())}.json"


def _read_state(path, request):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        cached_graph = record.get("graph") if isinstance(record, dict) else None
        if isinstance(cached_graph, dict) and cached_graph.get("schema_version") == CACHE_KEY_VERSION:
            if (cached_graph.get("document_id") != str(request.document_id)
                    or cached_graph.get("language") != request.language):
                raise ValueError("Cache scope mismatch")
            record = {**record, "graph": None, "seen": [], "legacy_graph": True}
        state = CacheState.model_validate(record)
    except FileNotFoundError:
        return CacheState()
    except (ValueError, OSError):
        raise AtlasError(503, "Atlas cache could not be read. Ask the operator to inspect the saved state.", "cache_invalid") from None
    graph = state.graph
    if graph and (graph.document_id != request.document_id or graph.language != request.language
                  or graph.schema_version != SCHEMA_VERSION):
        raise AtlasError(503, "Atlas cache could not be verified. Ask the operator to inspect the saved state.", "cache_invalid")
    return state


def _normalize(value):
    return " ".join(value.split())


def _evidence(refs, context, by_id, literal=None):
    sources = []
    for ref in refs:
        meta = context["citations"].get(ref.id)
        if meta is None:
            raise ValueError("Unknown source citation")
        text = _normalize(context["supplied"][meta["chunk_id"]])
        quote = _normalize(ref.quote)
        offset = text.find(quote)
        if offset < 0 or len(quote) < 16:
            raise ValueError("Unverifiable source quote")
        sources.append(SourceCitation.model_validate({
            **meta, "source_type": meta.get("source_type", "pdf"),
            "id": _stable_id("s", meta["chunk_id"], quote), "excerpt": text[offset:offset + len(quote)],
        }))
    if literal and not any(_normalize(literal) in source.excerpt for source in sources):
        raise ValueError("Clause or timing is absent from its evidence")
    return sources


def _validate_facts(values, sources):
    """Reject numeric and duration changes against the exact cited passages."""
    text = " ".join(values)
    excerpts = [source.excerpt for source in sources]
    for pattern in (NUMERIC_FACT, DURATION):
        stated = {fact.casefold() for fact in pattern.findall(text)}
        supported = {fact.casefold() for excerpt in excerpts for fact in pattern.findall(excerpt)}
        if not stated <= supported:
            raise ValueError("Numeric detail is absent from its evidence")


def _resolve_detail(detail, context, by_id):
    citations = _evidence(detail.citations, context, by_id)
    _validate_facts([detail.question, detail.answer], citations)
    return TopicDetail[SourceCitation](question=detail.question, answer=detail.answer, citations=citations)


def _merge_nodes(draft, root, existing, context, by_id, *, initial):
    pending = {node.id: node for node in draft.nodes}
    alias = "document" if initial else "selected"
    if len(pending) != len(draft.nodes) or pending.keys() & {"document", "selected"}:
        raise ValueError("Duplicate or reserved node IDs")
    if sum(node.parent_id in (None, alias) for node in draft.nodes) > (6 if initial else 8):
        raise ValueError("Too many direct branches")

    ids = {None: root, alias: root}
    nodes = []
    used = {node.id for node in existing}
    draft_ids = set()
    while pending:
        ready = [node for node in pending.values() if node.parent_id in ids]
        if not ready:
            raise ValueError("Unreachable node or hierarchy cycle")
        for node in ready:
            if node.category == "document":
                raise ValueError("Unexpected document node")
            citations = _evidence(node.citations, context, by_id, node.clause)
            _validate_facts([node.label, node.takeaway, node.description], citations)
            details = [_resolve_detail(detail, context, by_id) for detail in node.details]
            parent = ids[node.parent_id]
            node_id = _stable_id("n", parent, _normalize(node.label).casefold())
            if node_id in draft_ids:
                raise ValueError("Duplicate topic under the same parent")
            draft_ids.add(node_id)
            ids[node.id] = node_id
            del pending[node.id]
            if node_id not in used:
                nodes.append(AtlasNode(
                    id=node_id, label=node.label, category=node.category, parent_id=parent,
                    description=node.description, takeaway=node.takeaway, details=details,
                    clause=node.clause, citations=citations,
                    expansion="available" if node.expandable else "complete",
                ))
    return nodes, ids


def _assemble(request, state, draft, chunks, context, target):
    previous = state.graph
    by_id = {row["id"]: row for row in chunks}
    initial = previous is None
    root_id = "document" if initial else previous.root_id
    if initial:
        if not draft.nodes:
            raise ValueError("No supported topics")
        citations = _evidence(draft.citations, context, by_id)
        _validate_facts([draft.title, draft.summary], citations)
        root = AtlasNode(id=root_id, label=draft.title, category="document", description=draft.summary,
                         citations=citations)
        nodes = [root]
        edges = []
        timeline = [
            event.model_dump(exclude={"citations"}) | {
                "citations": _evidence(event.citations, context, by_id, event.timing)
            } for event in draft.timeline
        ]
    else:
        nodes, edges, timeline = list(previous.nodes), list(previous.edges), previous.timeline

    new_nodes, ids = _merge_nodes(draft, root_id if initial else target.id, nodes,
                                 context, by_id, initial=initial)
    if initial or new_nodes:
        edges.extend(AtlasEdge(
            id=_stable_id("g", node.parent_id, node.id), source_id=node.parent_id,
            target_id=node.id, type="group",
        ) for node in new_nodes)
    if target:
        nodes = [node.model_copy(update={"expansion": "complete" if new_nodes else "exhausted"})
                 if node.id == target.id else node for node in nodes]
    nodes.extend(new_nodes)

    known = {node.id: node.id for node in nodes}
    known.update({key: value for key, value in ids.items() if key is not None})
    legal_ids = {edge.id for edge in edges if edge.type == "legal"}
    for link in draft.links:
        source, destination = known.get(link.source_id), known.get(link.target_id)
        if not source or not destination or source == destination:
            raise ValueError("Invalid legal link")
        # Expansions may connect a new provision to an existing perspective.
        if not initial and not {source, destination} & {node.id for node in new_nodes}:
            continue
        link_id = _stable_id("l", source, destination)
        evidence = _evidence(link.citations, context, by_id)
        if link_id not in legal_ids:
            edges.append(AtlasEdge(id=link_id, source_id=source, target_id=destination,
                                   type="legal", relationship=link.relationship, citations=evidence))
            legal_ids.add(link_id)

    seen = set(state.seen) | {ref["chunk_id"] for ref in context["citations"].values()}
    pages = {row["metadata"]["page"] for row in chunks if "page" in row["metadata"]}
    selected_pages = {by_id[item]["metadata"]["page"] for item in seen
                      if item in by_id and "page" in by_id[item]["metadata"]}
    graph = AtlasGraph(
        document_id=request.document_id, language=request.language, schema_version=SCHEMA_VERSION,
        root_id=root_id, nodes=nodes, edges=edges, timeline=timeline,
        verification=previous.verification if previous else "full",
        coverage=Coverage(selected_chunks=len(seen), total_chunks=len(chunks),
                          selected_pages=len(selected_pages), total_pages=len(pages)),
    )
    return graph, sorted(seen)


def _overview_reference(payload, context, by_id):
    """Reuse a provider-supplied, verified reference for a neutral overview."""
    nodes = payload.get("nodes")
    for node in nodes[:18] if isinstance(nodes, list) else []:
        refs = node.get("citations") if isinstance(node, dict) else None
        for item in refs[:2] if isinstance(refs, list) else []:
            try:
                ref = EvidenceReference.model_validate(item)
                _evidence([ref], context, by_id)
            except ValueError:
                continue
            return ref
    return None


def _recover_draft(payload, contract, request, state, chunks, context, target):
    """Keep independently verified entries, never guess at missing evidence."""
    by_id = {row['id']: row for row in chunks}

    def recover(base, items, key, limit, *, cap=None):
        if not isinstance(items, list):
            return
        for item in items[:limit]:
            if cap is not None and len(base[key]) >= cap:
                break
            if key == "nodes" and isinstance(item, dict):
                details = item.get("details")
                verified = []
                if isinstance(details, list):
                    for detail in details[:2]:
                        try:
                            _resolve_detail(TopicDetail[EvidenceReference].model_validate(detail), context, by_id)
                        except ValueError:
                            continue
                        verified.append(detail)
                item = {**item, "details": verified}
            candidate = {**base, key: [*base[key], item]}
            try:
                draft = contract.model_validate(candidate)
                _assemble(request, state, draft, chunks, context, target)
            except ValueError:
                continue
            base.update(candidate)

    if target:
        base = {"nodes": [], "links": []}
    else:
        base = {"nodes": [], "links": [], "timeline": [],
                **{key: payload.get(key) for key in ("title", "summary", "citations")}}
        # Check overview evidence separately; a bad title/summary citation must not
        # force us to keep it or discard separately supported nodes.
        try:
            header = contract.model_validate(base)
            citations = _evidence(header.citations, context, by_id)
            _validate_facts([header.title, header.summary], citations)
        except ValueError:
            reference = _overview_reference(payload, context, by_id)
            if reference is None:
                return None
            title, summary = {
                "English": ("Document overview", "Open a topic to explore its supported details."),
                "Hindi": ("दस्तावेज़ का परिचय", "स्रोत में दिए गए विवरण देखने के लिए विषय खोलें।"),
                "Marathi": ("दस्तऐवजाचा आढावा", "स्रोतातील तपशील पाहण्यासाठी विषय उघडा."),
            }[request.language]
            base.update(title=title, summary=summary, citations=[reference.model_dump()])
    items = payload.get("nodes")
    if isinstance(items, list):
        pending = [item for item in items[:18] if isinstance(item, dict)]
        alias = "selected" if target else "document"
        # Visit parents before children even if the provider returned them out of order.
        for _ in range(8):
            known = {None, alias, *(node["id"] for node in base["nodes"])}
            ready = [item for item in pending if isinstance(item.get("parent_id"), (str, type(None)))
                     and item.get("parent_id") in known]
            if not ready:
                break
            pending = [item for item in pending if item not in ready]
            room = min(6, MAX_NODES - len(state.graph.nodes)) if target else 18
            recover(base, ready, "nodes", 18, cap=room)
            if len(base["nodes"]) >= room:
                break

    if not base["nodes"]:
        return None

    recover(base, payload.get("links"), "links", 3 if target else 8)
    if not target:
        recover(base, payload.get("timeline"), "timeline", 5)
    graph, seen = _assemble(request, state, contract.model_validate(base), chunks, context, target)
    return graph.model_copy(update={"verification": "partial"}), seen


def _request_limit():
    try:
        count = int(os.getenv("CLEARCLAUSE_ATLAS_REQUEST_LIMIT", "5"))
    except ValueError:
        count = 0
    if not 1 <= count <= 20:
        raise AtlasError(503, "Atlas request limit must be between 1 and 20.", "config_invalid")
    return count


def _normalize_citations(entry):
    if isinstance(entry.get("citations"), dict):
        entry["citations"] = [entry["citations"]]
    return entry


_DRAFT_FIELDS = frozenset(("nodes links timeline title summary citations id quote label category "
                           "description takeaway details parent_id clause expandable question answer "
                           "source_id target_id relationship timing_type timing").split())
_ERROR_TYPES = frozenset(("missing model_type list_type string_type bool_type literal_error extra_forbidden "
                          "string_pattern_mismatch string_too_short string_too_long too_long too_short value_error").split())
_EVIDENCE_FAILURES = {"No supported topics", "Unknown source citation", "Unverifiable source quote",
                      "Clause or timing is absent from its evidence", "Numeric detail is absent from its evidence"}


def _verify_response(raw, contract, request, state, chunks, context, target):
    try:
        payload = json.loads(raw, object_hook=_normalize_citations)
    except (ValueError, TypeError):
        raise AtlasError(502, "Cloudflare returned invalid JSON. Try a shorter section.",
                         "response_malformed", provider="cloudflare", stage="provider") from None
    try:
        draft = contract.model_validate(payload)
        if target and (len(draft.nodes) > min(6, MAX_NODES - len(state.graph.nodes)) or len(draft.links) > 3):
            raise ValueError("Branch exceeds generation limits")
        return _assemble(request, state, draft, chunks, context, target)
    except ValueError as exc:
        if isinstance(exc, ValidationError):
            issues = exc.errors(include_input=False, include_url=False, include_context=False)
            tags = []
            for issue in issues[:6]:
                path = ".".join(key for key in issue["loc"] if isinstance(key, str) and key in _DRAFT_FIELDS)
                kind = issue["type"] if issue["type"] in _ERROR_TYPES else "invalid"
                tags.append(f"{path or 'draft'}/{kind}")
            logger.warning("Atlas draft validation fields=%s", ",".join(tags))
            missing_evidence = all(issue["loc"] and issue["loc"][-1] == "citations" and
                                   issue["type"] in {"missing", "too_short"} for issue in issues)
        else:
            missing_evidence = str(exc) in _EVIDENCE_FAILURES
        if isinstance(payload, dict):
            recovered = _recover_draft(payload, contract, request, state, chunks, context, target)
            if recovered is not None:
                return recovered
        if missing_evidence:
            raise AtlasError(422, "Atlas could not verify meaningful document topics. Consult the source PDF.",
                             "no_evidence", provider="cloudflare", stage="verification") from None
        raise AtlasError(502, "Cloudflare returned an incompatible Atlas draft. Try a shorter section or report the error code.",
                         "draft_schema", provider="cloudflare", stage="verification") from None


def _prepare_request(settings, instructions, contract, language, task, focus, ranked, budget, compact):
    ranked = [row for row in ranked if len(_normalize(row["text"])) >= 16]
    if not ranked:
        raise AtlasError(422, "No passage is long enough to verify a source quote. "
                         "Use a PDF with selectable text or run OCR first.", "no_evidence")
    max_chars = BRANCH_CHARS if focus else OVERVIEW_CHARS
    excerpt_limit = max_chars if len(ranked) <= 3 else min(2400, max_chars // 12)
    if compact:
        max_chars //= 3
        excerpt_limit = 800
    while excerpt_limit >= 32:
        excerpts = [{**row, "text": row["text"][:excerpt_limit]} for row in ranked]
        context = build_context(excerpts, max_chars=max_chars)
        selected = {ref["chunk_id"] for ref in context["citations"].values()}
        context["supplied"] = {row["id"]: row["text"] for row in excerpts if row["id"] in selected}
        prompt = json.dumps({"task": task, "language": language, "focus": focus,
                             "passages": context["context"]}, ensure_ascii=False)
        size = serialized_size(settings, instructions, prompt, contract)
        if selected and size <= budget:
            return context, prompt, size
        max_chars = max(256, max_chars // 2)
        excerpt_limit //= 2
    raise AtlasError(413, "Atlas could not fit usable evidence within the request budget. "
                     "Try a shorter section or ask the operator to review the byte budget.", "request_size")


def _document_attempts(path, request, chunks):
    try:
        used = json.loads(path.read_text(encoding="utf-8"))["attempts"]
        if type(used) is not int or used < 0:
            raise ValueError("Invalid attempt count")
        return used
    except FileNotFoundError:
        # Import all language-specific budgets for the existing index once.
        total = 0
        for language in ("English", "Hindi", "Marathi"):
            local = request.model_copy(update={"language": language})
            total += _read_state(_cache_path(local, chunks), local).attempts
        return total
    except (TypeError, KeyError, ValueError, OSError):
        raise AtlasError(503, "Atlas budget records could not be verified. Contact the operator.",
                         "cache_invalid") from None


def visualize(request):
    attempts = []
    try:
        return _visualize(request, attempts)
    except AtlasError as exc:
        exc.attempts = attempts
        raise
    except (HistoryAccessError, FileNotFoundError):
        raise
    except (HistoryError, OSError):
        error = AtlasError(503, "Atlas storage is unavailable. Try again later.", "storage_unavailable",
                           stage="storage")
        error.attempts = attempts
        raise error from None


def _visualize(request, attempts):
    authorize(request)
    chunks = _indexed_chunks(str(request.document_id))
    if not chunks:
        raise AtlasError(404, "No indexed text. Upload a PDF with selectable text or run OCR first.", "no_text")
    path = _cache_path(request, chunks)
    limit = _request_limit()

    budget_path = CACHE_DIR / f"budget-{request.document_id}.json"
    with _history_lock(budget_path):
        used = _document_attempts(budget_path, request, chunks)
        state = _read_state(path, request)
        graph = state.graph
        target = None
        if isinstance(request, ExpandRequest):
            target = next((node for node in graph.nodes if node.id == request.node_id), None) if graph else None
            if target is None:
                raise AtlasError(404, "This Atlas node is stale. Reopen the saved graph.", "node_stale")
        if graph and (target is None or target.expansion != "available"):
            return AtlasResult(graph=graph, requests_used=used, request_limit=limit, cached=True)
        if state.legacy_graph and used >= limit:
            raise AtlasError(409, "This older Atlas cannot be verified and its saved budget is exhausted. "
                             "Ask the operator to review the document limit before regenerating.",
                             "legacy_budget")
        if used >= limit:
            raise AtlasError(429, "This document has reached its Atlas generation limit. Ask the operator to review the document budget.", "document_budget")
        if graph and len(graph.nodes) >= MAX_NODES:
            raise AtlasError(409, "This graph has reached its node limit. Explore an existing topic.", "node_limit")

        settings = atlas_settings()
        if target is None:
            contract = InitialDraft
            task = ATLAS_OVERVIEW
            ranked = _representative(chunks)
            focus = None
        else:
            contract = BranchDraft
            ranked, path_labels = _branch_context(chunks, graph, target)
            task = atlas_branch_task(min(6, MAX_NODES - len(graph.nodes)))
            focus = {"path": path_labels, "explanation": target.description,
                     "existing_children": [node.label for node in graph.nodes if node.parent_id == target.id]}
        budget = request_budget()
        instructions = ATLAS_INSTRUCTIONS
        previous_size = None
        for attempt in range(2):
            compact = attempt == 1
            if compact:
                instructions = COMPACT_INSTRUCTIONS
            context, prompt, size = _prepare_request(
                settings, instructions, contract, request.language, task, focus, ranked,
                min(budget, previous_size - 1) if compact else budget, compact)
            # Reserve durably before dispatch so a crash cannot grant a free retry.
            used += 1
            _atomic_write(budget_path, {"attempts": used})
            state.attempts += 1
            _atomic_write(path, state.model_dump(mode="json"))
            logger.info("Atlas send attempt=%d document_attempt=%d bytes=%d mode=%s",
                        attempt + 1, used, size, "compact" if compact else "full")
            try:
                attempts.append({"provider": settings.name, "code": "sent"})
                raw = generate_json(settings, instructions, prompt, contract)
                state.graph, state.seen = _verify_response(raw, contract, request, state, chunks, context, target)
                break
            except AtlasError as exc:
                attempts[-1]["code"] = exc.code
                if compact or used >= limit or exc.code not in FORMAT_ERRORS | {"request_size"}:
                    raise
                previous_size = size
        attempts[-1]["code"] = "verified"
        state.legacy_graph = False
        _atomic_write(path, state.model_dump(mode="json"))
        return AtlasResult(graph=state.graph, requests_used=used, request_limit=limit, cached=False,
                           provider_used=settings.name, attempts=attempts)
