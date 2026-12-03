from xml.sax.saxutils import escape


def build_context(results, max_chars=12000):
    """Render complete evidence blocks and map their labels to source locations."""
    blocks = []
    citations = {}
    seen_ids = set()
    remaining = max_chars

    for chunk in results:
        chunk_id = chunk["id"]
        if chunk_id in seen_ids:
            continue
        metadata = chunk["metadata"]
        label = f"S{len(citations) + 1}"
        block = (
            f"[{label}]\n"
            f"Source: {metadata['source']}\n"
            f"Page: {metadata['page']}\n"
            f"Text: {chunk['text']}\n\n"
        )
        cost = len(escape(block))
        if cost > remaining:
            continue
        remaining -= cost
        citations[label] = {
            "source": metadata["source"],
            "page": metadata["page"],
            "chunk_id": chunk_id,
        }
        if "document_id" in metadata:
            citations[label]["document_id"] = metadata["document_id"]
        blocks.append(block)
        seen_ids.add(chunk_id)

    return {"context": "".join(blocks), "citations": citations}
