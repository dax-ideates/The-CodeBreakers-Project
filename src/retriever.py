from store import model, collection     #store is that store.py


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



if __name__ == "__main__":
    question = input("Enter your question: ")
    results = semantic_search(question)

    print(results)