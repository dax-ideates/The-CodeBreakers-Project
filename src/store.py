import os
from dotenv import load_dotenv

load_dotenv()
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

sentences = [
    "The landlord must return the security deposit.",
    "The tenant should get their money back.",
    "The electricity bill has not been paid."
]


vectors = model.encode(sentences)

print(vectors.shape)        #prints the Dimensions of the array

similarities = model.similarity(vectors, vectors)

print(similarities)