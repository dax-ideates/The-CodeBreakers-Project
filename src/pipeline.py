from pathlib import Path

from .citations import resolve_citations, validate_citations
from .context_builder import build_context
from .prompts import build_prompt


def index_document(pdf_path):
    """Index a PDF in the shared collection and return its chunk count."""
    from .ingest import create_chunks, extract_pdf

    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() != ".pdf":
        raise ValueError("The document must be a PDF")
    chunks = create_chunks(extract_pdf(path))
    if not chunks:
        raise ValueError("The PDF contains no extractable text")

    from .store import generate_embeddings, store_chunks

    store_chunks(chunks, generate_embeddings(chunks))
    return len(chunks)


def answer_question(
    query, language="English", top_k=5, *, pdf_path=None,
    retrieval="reranked", generate=None,
):
    """Optionally index a PDF, then answer from the shared collection.

    Supply generate(prompt) to test without the Gemini adapter.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Query must be a non-empty string")
    if not isinstance(language, str) or not language.strip():
        raise ValueError("Language must be a non-empty string")
    if type(top_k) is not int or top_k < 1:
        raise ValueError("top_k must be a positive integer")
    if retrieval not in ("semantic", "keyword", "hybrid", "reranked"):
        raise ValueError("Unknown retrieval mode")

    if pdf_path is not None:
        index_document(pdf_path)

    from .retriever import hybrid_search, keyword_search, reranked_search, semantic_search

    search = {
        "semantic": semantic_search,
        "keyword": keyword_search,
        "hybrid": hybrid_search,
        "reranked": reranked_search,
    }[retrieval]
    built = build_context(search(query.strip(), top_k=top_k))
    citation_map = built["citations"]
    if not citation_map:
        return {
            "answer": "",
            "citations": {},
            "validation": validate_citations("", {}),
            "status": "no_evidence",
        }

    if generate is None:
        from . import LLM

        generate = getattr(LLM, "call_gemini", None)
        if generate is None:
            raise RuntimeError(
                "src.LLM must export call_gemini(prompt), or pass a generate callback."
            )

    prompt = build_prompt(query.strip(), built["context"], language=language.strip())
    answer = generate(prompt)
    validation = validate_citations(answer, citation_map)
    if not validation["is_valid"]:
        status = "invalid_citations"
    elif not validation["has_citations"]:
        status = "uncited"
    else:
        status = "citations_resolved"
    return {
        "answer": answer,
        "citations": resolve_citations(answer, citation_map),
        "validation": validation,
        "status": status,
    }
