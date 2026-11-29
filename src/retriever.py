from store import model, collection     #store is that store.py
from rank_bm25 import BM25Okapi

def semantic_search(question, top_k=5):

    query_vector = model.encode(question)               #query vector is an array. fir to search from hugging face, we must give it a list

    results = collection.query(                         #collection.query searches the database from chromaDB
        query_embeddings=[query_vector.tolist()],           #ChromaDB supports searching multiple questions simultaneously.
        n_results=top_k                                      #results is a dict, sent from chromaDB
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
     


    return formatted_results                     

def keyword_search(query, top_k=5):
    res_dic=collection.get()
    documents= res_dic["documents"]
    tokenized_docs = [
    doc.lower().split() for doc in documents
    ]

    bm25 = BM25Okapi(tokenized_docs)
    scores=bm25.get_scores(query.lower().split())

    sorted_indices = scores.argsort()[::-1]
    bm_results = []
    for i in sorted_indices[:top_k]:
        bm_results.append({
            "id": res_dic["ids"][i],
            "text": res_dic["documents"][i],
            "metadata": res_dic["metadatas"][i],
            "score": scores[i]
        })

    return bm_results


if __name__ == "__main__":
    question = input("Enter your question: ")
    results = semantic_search(question)

    print(results)