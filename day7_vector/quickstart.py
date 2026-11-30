from sentence_transformers import SentenceTransformer, util

model = SentenceTransformer("all-MiniLM-L6-v2")

sentences = [
    "How can I reschedule my doctor appointment?",
    "I need to shift my clinic visit to another day.",
    "Where is the hospital car parking entrance?",
]

embeddings = model.encode(sentences, convert_to_tensor=True)

sim_related = util.cos_sim(embeddings[0], embeddings[1]).item()
sim_unrelated = util.cos_sim(embeddings[0], embeddings[2]).item()

print(f"Embedding dimension: {embeddings.shape[1]}")
print(f"Related pair cosine similarity:   {sim_related:.4f}")
print(f"Unrelated pair cosine similarity: {sim_unrelated:.4f}")