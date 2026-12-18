"""PDF -> chunks -> Chroma; plus question bank seeding."""
import io
import json
import pathlib

from pypdf import PdfReader

from llm import collection, embed


def pdf_text(data: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)


def chunk(text: str, size: int = 800, overlap: int = 100) -> list[str]:
    text = " ".join(text.split())
    step = size - overlap
    return [text[i:i + size] for i in range(0, len(text), step) if text[i:i + size].strip()]


def ingest_session(sid: str, resume_text: str, jd_text: str):
    """Store resume + JD chunks tagged with the session id."""
    docs, metas = [], []
    for src, text in (("resume", resume_text), ("jd", jd_text)):
        for c in chunk(text):
            docs.append(c)
            metas.append({"session_id": sid, "source": src})
    if not docs:
        return
    collection("docs").add(
        ids=[f"{sid}-{i}" for i in range(len(docs))],
        documents=docs, metadatas=metas, embeddings=embed(docs),
    )


def seed_questions():
    """Load question_bank.json once."""
    col = collection("questions")
    if col.count() > 0:
        return
    qs = json.loads((pathlib.Path(__file__).parent / "question_bank.json").read_text(encoding="utf-8"))
    texts = [q["question"] for q in qs]
    col.add(
        ids=[f"q{i}" for i in range(len(qs))],
        documents=texts,
        metadatas=[{"topic": q["topic"], "ideal": q["ideal"]} for q in qs],
        embeddings=embed(texts),
    )


def similar_questions(query: str, k: int = 4) -> list[dict]:
    """Bank questions nearest to the query, with topic and ideal hint."""
    col = collection("questions")
    res = col.query(query_embeddings=embed([query]), n_results=k)
    return [
        {"question": d, "topic": m["topic"], "ideal": m["ideal"]}
        for d, m in zip(res["documents"][0], res["metadatas"][0])
    ]
