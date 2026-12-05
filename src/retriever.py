from .store import model, collection     #store is that store.py
from .config import hosted
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L6-v2")

def _document_filter(document_id):
    return {"document_id": document_id} if document_id is not None else None


def semantic_search(question, top_k=5, *, document_id=None):
    if top_k <= 0 or collection.count() == 0:
        return []

    query_vector = model.encode(question, normalize_embeddings=True) if hosted() else model.encode(question)

    results = collection.query(                         #collection.query searches the database from chromaDB
        query_embeddings=[query_vector.tolist()],           #ChromaDB supports searching multiple questions simultaneously.
        where=_document_filter(document_id),
        n_results=min(top_k, collection.count())                                      #results is a dict, sent from chromaDB
    )
    formatted_results=[]

    for index, chunk_id in enumerate(results["ids"][0]):
        formatted_results.append(
            {
                "id":chunk_id,
                "text":results["documents"][0][index],
                "metadata": results["metadatas"][0][index],
                "distance" :results["distances"][0][index]
            }
        )

    return formatted_results                    #BONUS: CHROMADB alr gives you ranked results

def _keyword_records(document_id):
    where = _document_filter(document_id)
    if not hosted():
        return collection.get(where=where)

    records = {"ids": [], "documents": [], "metadatas": []}
    page_size = 200
    while True:
        page = collection.get(where=where, limit=page_size, offset=len(records["ids"]))
        for key in records:
            records[key].extend(page[key])
        if len(page["ids"]) < page_size:
            return records


def keyword_search(query, top_k=5, *, document_id=None):
    if top_k <= 0:
        return []
    res_dic = _keyword_records(document_id)
    documents= res_dic["documents"]
    if not documents:
        return []
    tokenized_docs = [
    doc.lower().split() for doc in documents
    ]

    bm25 = BM25Okapi(tokenized_docs)
    scores=bm25.get_scores(query.lower().split())

    sorted_indices = (-scores).argsort(kind="stable")
    bm_results = []
    for i in sorted_indices[:top_k]:
        bm_results.append({
            "id": res_dic["ids"][i],
            "text": res_dic["documents"][i],
            "metadata": res_dic["metadatas"][i],
            "score": scores[i]
        })

    return bm_results

def hybrid_search(query, top_k=5, k=60, *, document_id=None):
    semantic_results = semantic_search(query, top_k=20, document_id=document_id)
    bm25_results = keyword_search(query, top_k=20, document_id=document_id)

    rrf_scores = {}
    chunk_data = {}
    hybrid_results=[]
    for rank, chunk in enumerate(semantic_results, start=1):
        chunk_id=chunk["id"]
        contribution = 1/ (k+rank)
        chunk_data[chunk_id]=chunk
        rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0) + contribution

    for rank, chunk in enumerate(bm25_results, start=1):
        chunk_id = chunk["id"]
        contribution = 1 / (k + rank)
        chunk_data[chunk_id]=chunk
        rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0) + contribution       #this line actually, if chunkA came in both results, say rank1 in Sem, rank3 in bm, this cmd will directly add those, cuz Duplicate chunks are automatically merged because dictionary keys are unique

    sorted_ids = sorted(        #sorted_ids is list of IDs, jiske andar keys are in descending order of their value (rrf scores), meaning the rank 1 is on the top
    rrf_scores,
    key=rrf_scores.get,
    reverse=True
    )

    for chunk_id in sorted_ids[:top_k]:
        chunk = chunk_data[chunk_id]

        hybrid_results.append({
                "id":chunk_id,
                "text": chunk["text"],
                "metadata":chunk["metadata"],
                "rrf_score":rrf_scores[chunk_id]
                })
    return hybrid_results

def reranked_search(query, top_k=5, *, document_id=None):
    candidates = hybrid_search(query, top_k=max(15, top_k), document_id=document_id)
    if not candidates:
        return []
    idk = []
    for candidate in candidates:
        idk.append((query,candidate["text"]))

    scores=reranker.predict(idk)                       #a list
    sorted_ranks = (-scores).argsort(kind="stable")           #NOT the OG LIST LMAO. ARGSORT RETURNS INDICES ka list. like [1,1.2,1.1] will give [1,2,0]
    reranked_results=[]
    for index in sorted_ranks[:top_k]:                          #iterate thru the reranked order to create correct dicts
        candidate = candidates[index]
        reranked_results.append({
            "id": candidate["id"],
            "text":candidate["text"] ,
            "metadata": candidate["metadata"],
            "rrf_score": candidate["rrf_score"],
            "rerank_score": float(scores[index])
        })
    return reranked_results






if __name__ == "__main__":
    question = input("Enter your question: ")
    results = semantic_search(question)

    print(results)
