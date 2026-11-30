from pathlib import Path
from src.ingest import extract_pdf, create_chunks
from src.store import generate_embeddings, store_chunks, collection

file_path = Path("data/laws/sample.pdf")

pages = extract_pdf(file_path)
chunks = create_chunks(pages)

print("Total chunks:", len(chunks))

vectors = generate_embeddings(chunks)

print("Embedding shape:", vectors.shape)

store_chunks(chunks, vectors)

print("Total stored chunks:", collection.count())