"""InterviewPilot API."""
import os
import secrets
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import db
from ingest import ingest_session, pdf_text, seed_questions, similar_questions
from llm import chat_json, retrieve

load_dotenv()
N_QUESTIONS = 5


@asynccontextmanager
async def lifespan(app):
    db.init()
    seed_questions()
    yield


def check_key(x_api_key: str = Header(default="")):
    """Shared-secret check; skipped when API_KEY is unset (local dev)."""
    key = os.getenv("API_KEY", "")
    if key and not secrets.compare_digest(x_api_key, key):
        raise HTTPException(401, "Invalid or missing API key")


app = FastAPI(lifespan=lifespan, dependencies=[Depends(check_key)])
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def next_question(sid: str, role: str, jd: str) -> str:
    """Generate a tailored question from resume/JD chunks + bank examples."""
    asked = [t["question"] for t in db.turns(sid)]
    ctx = retrieve("docs", f"{role} {jd[:500]}", k=5, where={"session_id": sid})
    bank = similar_questions(f"{role} {jd[:300]}", k=4)
    prompt = (
        f"Role: {role}\n\nCONTEXT (resume + JD):\n" + "\n---\n".join(ctx)
        + "\n\nEXAMPLE QUESTIONS FROM BANK:\n" + "\n".join(f"[{b['topic']}] {b['question']}" for b in bank)
        + "\n\nALREADY ASKED:\n" + ("\n".join(asked) or "none")
        + f"\n\nThis is question {len(asked) + 1} of {N_QUESTIONS}. Vary topics (technical and behavioral)."
    )
    out = chat_json(
        "You are a mock interviewer. Ask ONE tailored interview question, not repeating earlier ones. "
        'Return {"question": "..."}.',
        prompt,
    )
    return out["question"]


@app.post("/session/start")
async def start(role: str = Form(...), jd_text: str = Form(...), resume: UploadFile = File(...)):
    try:
        resume_text = pdf_text(await resume.read())
    except Exception:
        raise HTTPException(400, "Resume must be a valid PDF (not .docx).")
    sid = db.create_session(role, jd_text)
    ingest_session(sid, resume_text, jd_text)
    q = next_question(sid, role, jd_text)
    db.add_question(sid, q)
    return {"session_id": sid, "question": q}


class Answer(BaseModel):
    answer: str


@app.post("/session/{sid}/answer")
def answer(sid: str, body: Answer):
    s = db.get_session(sid)
    if not s:
        raise HTTPException(404, "session not found")
    turn = db.pending_turn(sid)
    if not turn:
        return {"done": True}
    bank = similar_questions(turn["question"], k=1)
    ref = bank[0]["ideal"] if bank else ""
    ev = chat_json(
        "You are a strict interview evaluator. Score the answer 1-10. Return "
        '{"score": number, "strengths": "...", "improve": "...", "ideal_answer": "..."}.',
        f"Role: {s['role']}\nQuestion: {turn['question']}\nCandidate answer: {body.answer}\n"
        f"Reference notes (may be loosely related): {ref}",
    )
    try:
        score = max(1.0, min(10.0, float(ev.get("score", 5))))
    except (TypeError, ValueError):
        score = 5.0
    db.save_answer(turn["id"], body.answer, score, str(ev.get("strengths", "")),
                   str(ev.get("improve", "")), str(ev.get("ideal_answer", "")))
    if len(db.turns(sid)) >= N_QUESTIONS:
        return {"done": True}
    q = next_question(sid, s["role"], s["jd_text"])
    db.add_question(sid, q)
    return {"question": q}


@app.get("/session/{sid}/report")
def report(sid: str):
    if not db.get_session(sid):
        raise HTTPException(404, "session not found")
    ts = [t for t in db.turns(sid) if t["answer"] is not None]
    overall = round(sum(t["score"] for t in ts) / len(ts), 1) if ts else None
    keys = ("question", "answer", "score", "strengths", "improve", "ideal_answer")
    return {"overall": overall, "turns": [{k: t[k] for k in keys} for t in ts]}


@app.get("/history")
def history():
    return [
        {"id": r["id"], "role": r["role"], "ts": r["ts"],
         "overall_score": round(r["overall_score"], 1) if r["overall_score"] is not None else None}
        for r in db.history()
    ]
