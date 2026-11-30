from functools import lru_cache

from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

from .store import collection, model


def semantic_search(question, top_k=5):
    result_count = min(top_k, collection.count())
    if result_count <= 0:
        return []

    query_vector = model.encode(question)
    results = collection.query(
        query_embeddings=[query_vector.tolist()],
        n_results=result_count,
    )
    return [
        {
            "id": chunk_id,
            "text": results["documents"][0][index],
            "metadata": results["metadatas"][0][index],
            "distance": results["distances"][0][index],
        }
        for index, chunk_id in enumerate(results["ids"][0])
    ]


def keyword_search(query, top_k=5):
    if top_k <= 0:
        return []

    results = collection.get(include=["documents", "metadatas"])
    if not results["documents"]:
        return []

    corpus = [document.lower().split() for document in results["documents"]]
    scores = BM25Okapi(corpus).get_scores(query.lower().split())
    ranked_indices = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    return [
        {
            "id": results["ids"][index],
            "text": results["documents"][index],
            "metadata": results["metadatas"][index],
            "score": float(scores[index]),
        }
        for index in ranked_indices[:top_k]
    ]


def hybrid_search(query, top_k=5, k=60):
    if top_k <= 0:
        return []

    candidate_count = max(20, top_k)
    rankings = (
        semantic_search(query, top_k=candidate_count),
        keyword_search(query, top_k=candidate_count),
    )
    scores = {}
    chunks = {}
    for results in rankings:
        for rank, chunk in enumerate(results, start=1):
            chunk_id = chunk["id"]
            chunks[chunk_id] = chunk
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (k + rank)

    ranked_ids = sorted(scores, key=scores.__getitem__, reverse=True)
    return [
        {
            "id": chunk_id,
            "text": chunks[chunk_id]["text"],
            "metadata": chunks[chunk_id]["metadata"],
            "rrf_score": scores[chunk_id],
        }
        for chunk_id in ranked_ids[:top_k]
    ]


@lru_cache(maxsize=1)
def _get_reranker():
    return CrossEncoder("cross-encoder/ms-marco-MiniLM-L6-v2")


def reranked_search(query, top_k=5):
    if top_k <= 0:
        return []

    candidates = hybrid_search(query, top_k=max(15, top_k))
    if not candidates:
        return []

    pairs = [(query, candidate["text"]) for candidate in candidates]
    scores = _get_reranker().predict(pairs)
    ranked_indices = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    return [
        {**candidates[index], "rerank_score": float(scores[index])}
        for index in ranked_indices[:top_k]
    ]


if __name__ == "__main__":
    question = input("Enter your question: ")
    print(semantic_search(question))
