from unittest.mock import patch
from src.retriever import keyword_search

# 1. Sample corpus mimicking ChromaDB's collection.get() output
SAMPLE_COLLECTION = {
    "ids": ["chunk_1", "chunk_2", "chunk_3", "chunk_4", "chunk_5"],
    "documents": [
        "The tenant must pay monthly rent on the first day of each month.",
        "Clause 7 covers early termination rights and notice periods.",
        "Clause 12 covers security deposits and damage deductions.",
        "Late rent incurs a 5% penalty if rent is unpaid after 5 days.",
        "Termination of the lease requires 60 days written notice."
    ],
    "metadatas": [
        {"page": 1, "section": "Payment"},
        {"page": 3, "section": "Termination"},
        {"page": 5, "section": "Deposits"},
        {"page": 1, "section": "Payment"},
        {"page": 3, "section": "Termination"}
    ]
}

# 2. Sample test queries covering different behaviors
TEST_QUERIES = [
    ("termination rights", "Exact multi-word match -> chunk_2 should rank #1"),
    ("rent", "Term frequency check -> chunk_4 (mentions 'rent' twice) should beat chunk_1"),
    ("Clause 12", "Case-insensitivity check -> chunk_3 should rank #1"),
    ("subletting pets", "Zero-match check -> all scores will be 0.0"),
    ("notice", "Punctuation trap -> chunk_5 has 'notice.' so it won't match 'notice'")
]

def test_keyword_search():
    # Replace collection.get with our sample dictionary during the test
    with patch("src.retriever.collection.get", return_value=SAMPLE_COLLECTION):
        for query, description in TEST_QUERIES:
            print(f"\nQuery: '{query}' ({description})")
            results = keyword_search(query, top_k=3)
            
            for rank, item in enumerate(results, start=1):
                print(f"  {rank}. [{item['id']}] score={item['score']:.4f} | {item['text']}")

if __name__ == "__main__":
    test_keyword_search()