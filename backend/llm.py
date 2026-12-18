"""LLM + embeddings + retrieval helpers."""
import json
import os

import chromadb
import requests
from dotenv import load_dotenv

load_dotenv()

PROVIDER = os.getenv("LLM_PROVIDER", "groq")
_client = chromadb.PersistentClient(path="./chroma_db")
_model = None


def collection(name: str):
    return _client.get_or_create_collection(name)


def embed(texts: list[str]) -> list[list[float]]:
    global _model
    if _model is None:  # lazy: model load is slow
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model.encode(texts).tolist()


def retrieve(name: str, query: str, k: int = 4, where: dict | None = None) -> list[str]:
    """Top-k chunk texts from a Chroma collection."""
    col = collection(name)
    if col.count() == 0:
        return []
    res = col.query(query_embeddings=embed([query]), n_results=k, where=where)
    return res["documents"][0]


def _endpoint():
    if PROVIDER == "ollama":
        base = os.getenv("OLLAMA_URL", "http://localhost:11434")
        return f"{base}/v1/chat/completions", os.getenv("OLLAMA_MODEL", "llama3.2:3b"), {}
    key = os.getenv("GROQ_API_KEY", "")
    return (
        "https://api.groq.com/openai/v1/chat/completions",
        os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
        {"Authorization": f"Bearer {key}"},
    )


def chat(system: str, user: str, json_mode: bool = False, temperature: float = 0.5) -> str:
    url, model, headers = _endpoint()
    body = {
        "model": model,
        "temperature": temperature,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = requests.post(url, json=body, headers=headers, timeout=120)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def chat_json(system: str, user: str) -> dict:
    """JSON mode + one retry on parse failure."""
    sys = system + "\nRespond with a single valid JSON object only."
    for attempt in range(2):
        out = chat(sys, user, json_mode=True, temperature=0.3)
        try:
            return json.loads(out)
        except json.JSONDecodeError:
            user += "\n\nYour previous reply was not valid JSON. Return ONLY valid JSON."
    raise ValueError("LLM did not return valid JSON")
