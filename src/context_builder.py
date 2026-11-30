def build_context(results, max_chars=12000):

    context_string = ""
    citation_map = {}
    char_counter = 0
    seen_ids = set()

    for chunk in results:

        if chunk["id"] in seen_ids:
            continue

        citation_id = f"S{len(citation_map) + 1}"

        block = (
            f"[{citation_id}]\n"
            f"Source: {chunk['metadata']['source']}\n"
            f"Page: {chunk['metadata']['page']}\n"
            f"Text: {chunk['text']}\n\n"
        )

        char_counter += len(block)

        if char_counter > max_chars:
            break

        citation_map[citation_id] = {
            "source": chunk["metadata"]["source"],
            "page": chunk["metadata"]["page"],
            "chunk_id": chunk["id"]
        }

        context_string += block
        seen_ids.add(chunk["id"])

    return {
        "context": context_string,
        "citations": citation_map
    }