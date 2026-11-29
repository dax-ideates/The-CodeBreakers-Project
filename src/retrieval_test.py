from src.retriever import (
    semantic_search,
    keyword_search,
    hybrid_search,
    reranked_search
)

query = input("Enter your query: ")

methods = {
    "Semantic": semantic_search,
    "BM25": keyword_search,
    "Hybrid": hybrid_search,
    "Reranked": reranked_search
}

for name, method in methods.items():
    print("\n", name)

    results = method(query, top_k=5)

    for rank, chunk in enumerate(results, start=1):
        print(rank, chunk["id"])
        print(chunk["text"][:250])
        print()