import os
from dotenv import load_dotenv
from .ingest import extract_pdf, create_chunks, file_path
import chromadb
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
hf_token = os.getenv("HF_TOKEN")
if not hf_token:
    raise ValueError("HF_TOKEN was not found. Check your .env file name and location.")

from sentence_transformers import SentenceTransformer
#load the model using its token
model = SentenceTransformer(
    "all-MiniLM-L6-v2",
    token=hf_token,
    device="cpu",
)
model.half()

client = chromadb.PersistentClient(                     #creates or opens a database on the disk
    path=os.getenv("CLEARCLAUSE_INDEX_DIR", str(ROOT / "data" / "chroma"))
)

collection = client.get_or_create_collection(
    name="legal_documents",
    embedding_function=None,
    configuration={"hnsw": {"space": "cosine"}}          #using the cos function. hnsw is that algorithm of tracing points until we get the closest points, or cos highest
)

def generate_embeddings(chunks):
    texts=[]
    
    for chunk in chunks:
        texts.append(chunk.get("text"))
    
    vectors=model.encode(texts)
    return vectors                              #.encode returns a numpy array

def store_chunks(chunks, vectors, *, document_id=None):
    ids = []
    documents = []
    metadatas = []

    for chunk in chunks:
        uid = f"{chunk['source']}_p{chunk.get('page', 0)}_c{chunk['chunk_index']}"
        if document_id is not None:
            uid = f"{document_id}:p{chunk.get('page', 0)}:c{chunk['chunk_index']}"
        ids.append(uid)
        documents.append(chunk["text"])
        metadatas.append({
            "source": chunk["source"],
            **({"page": chunk["page"]} if "page" in chunk else {}),
            **{k: chunk[k] for k in ("source_type", "source_url", "title", "heading") if k in chunk},
            "chunk_index": chunk["chunk_index"]
        })
        if document_id is not None:
            metadatas[-1]["document_id"] = document_id
    collection.upsert(
        ids=ids,
        documents=documents,
        metadatas=metadatas,
        embeddings=vectors.tolist()
    )
    return None

if(__name__ == "__main__"):
    pages = extract_pdf(file_path)
    chunks = create_chunks(pages) 
    vectors = generate_embeddings(chunks)

    print(vectors.shape)