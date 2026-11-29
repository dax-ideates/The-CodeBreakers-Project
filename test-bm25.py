from rank_bm25 import BM25Okapi

documents = [
    "The tenant must pay monthly rent",
    "Clause 7 covers termination rights",
    "Clause 12 covers security deposits"
]

tokenized_docs = [
    doc.lower().split() for doc in documents
]

bm25 = BM25Okapi(tokenized_docs)

query = "termination rights"
scores = bm25.get_scores(query.lower().split())

print(scores)