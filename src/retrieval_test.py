import argparse
import sys

from src.retriever import ( hybrid_search, keyword_search, reranked_search, semantic_search )
from .store import collection


def main():
    sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Smoke-test all four retrieval methods.")
    parser.add_argument("query", nargs="?", help="Question about the indexed PDF")
    args = parser.parse_args()
    query = (args.query if args.query is not None else input("Enter your query: ")).strip()
    if not query:
        parser.error("Enter a non-empty query.")

    count = collection.count()
    if count == 0:
        parser.exit(1, "The collection is empty. Run python index_documents.py first.\n")

    print(f"Indexed chunks: {count}")
    methods = (
        ("Semantic", semantic_search),
        ("BM25", keyword_search),
        ("Hybrid", hybrid_search),
        ("Reranked", reranked_search),
    )
    empty_methods = []
    for name, search in methods:
        results = search(query, top_k=5)
        print(f"\n{name} ({len(results)} results)")
        if not results:
            empty_methods.append(name)
        for rank, chunk in enumerate(results, start=1):
            print(f"{rank}. {chunk['id']}")
            print(chunk["text"][:250])

    if empty_methods:
        parser.exit(1, f"Expected results from: {', '.join(empty_methods)}\n")


if __name__ == "__main__":
    main()
from src.context_builder import build_context
query="does the employer having more than twenty employees apply for registeration?"
results = reranked_search(query, top_k=5)
context_data = build_context(results)

print(context_data["context"])
print(context_data["citations"])
print("Total characters:", len(context_data["context"]))