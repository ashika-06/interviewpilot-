"""SQLite storage (sqlite3, no ORM)."""
import sqlite3
import time
import uuid

DB = "interviewpilot.db"


def _conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS sessions(
            id TEXT PRIMARY KEY, role TEXT, jd_text TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS turns(
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, idx INTEGER,
            question TEXT, answer TEXT, score REAL,
            strengths TEXT, improve TEXT, ideal_answer TEXT);
        """)


def create_session(role: str, jd_text: str) -> str:
    sid = uuid.uuid4().hex[:12]
    with _conn() as c:
        c.execute("INSERT INTO sessions VALUES(?,?,?,?)", (sid, role, jd_text, time.time()))
    return sid


def get_session(sid: str):
    with _conn() as c:
        return c.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()


def add_question(sid: str, question: str):
    with _conn() as c:
        n = c.execute("SELECT COUNT(*) FROM turns WHERE session_id=?", (sid,)).fetchone()[0]
        c.execute("INSERT INTO turns(session_id, idx, question) VALUES(?,?,?)", (sid, n, question))


def pending_turn(sid: str):
    """The latest unanswered turn."""
    with _conn() as c:
        return c.execute(
            "SELECT * FROM turns WHERE session_id=? AND answer IS NULL ORDER BY idx LIMIT 1", (sid,)
        ).fetchone()


def save_answer(turn_id: int, answer: str, score: float, strengths: str, improve: str, ideal: str):
    with _conn() as c:
        c.execute(
            "UPDATE turns SET answer=?, score=?, strengths=?, improve=?, ideal_answer=? WHERE id=?",
            (answer, score, strengths, improve, ideal, turn_id),
        )


def turns(sid: str):
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM turns WHERE session_id=? ORDER BY idx", (sid,))]


def history():
    with _conn() as c:
        rows = c.execute("""
            SELECT s.id, s.role, s.ts, AVG(t.score) AS overall_score
            FROM sessions s LEFT JOIN turns t ON t.session_id = s.id
            GROUP BY s.id ORDER BY s.ts DESC""").fetchall()
        return [dict(r) for r in rows]
