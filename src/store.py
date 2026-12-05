import os
from dotenv import load_dotenv
from .ingest import extract_pdf, create_chunks, file_path
from .config import hosted
import chromadb
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
hf_token = os.getenv("HF_TOKEN")
if not hf_token and not hosted():
    raise ValueError("HF_TOKEN was not found. Check your .env file name and location.")

from sentence_transformers import SentenceTransformer
#load the model using its token
model = SentenceTransformer(
    "all-MiniLM-L6-v2",
    token=hf_token,
    device="cpu",
)
if hosted():
    client = chromadb.CloudClient()
    collection_config = None
else:
    model.half()
    client = chromadb.PersistentClient(path=str(ROOT / "data" / "chroma"))
    collection_config = {"hnsw": {"space": "cosine"}}

collection = client.get_or_create_collection(
    name="legal_documents",
    embedding_function=None,
    configuration=collection_config,
)

def generate_embeddings(chunks):
    texts=[]
    
    for chunk in chunks:
        texts.append(chunk.get("text"))
    
    # Unit vectors preserve cosine ranking when the hosted collection uses L2.
    vectors = model.encode(texts, normalize_embeddings=True) if hosted() else model.encode(texts)
    return vectors                              #.encode returns a numpy array

def store_chunks(chunks, vectors, *, document_id=None):
    ids = []
    documents = []
    metadatas = []

    for chunk in chunks:
        uid = f"{chunk['source']}_p{chunk['page']}_c{chunk['chunk_index']}"
        if document_id is not None:
            uid = f"{document_id}:p{chunk['page']}:c{chunk['chunk_index']}"
        ids.append(uid)
        documents.append(chunk["text"])
        metadatas.append({
            "source": chunk["source"],
            "page": chunk["page"],
            "chunk_index": chunk["chunk_index"]
        })
        if document_id is not None:
            metadatas[-1]["document_id"] = document_id
    embeddings = vectors.tolist()
    batch_size = 200 if hosted() else max(1, len(ids))
    for start in range(0, len(ids), batch_size):
        batch = slice(start, start + batch_size)
        collection.upsert(
            ids=ids[batch],
            documents=documents[batch],
            metadatas=metadatas[batch],
            embeddings=embeddings[batch],
        )
    return None

if(__name__ == "__main__"):
    pages = extract_pdf(file_path)
    chunks = create_chunks(pages) 
    vectors = generate_embeddings(chunks)

    print(vectors.shape)
