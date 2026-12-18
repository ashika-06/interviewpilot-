"""InterviewPilot UI: Setup, Interview, Report, History."""
import os
import time

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
API = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
PAGES = ["Setup", "Interview", "Report", "History"]
TOTAL = 5

st.set_page_config(page_title="InterviewPilot", page_icon="🎤")


def call(method, path, **kw):
    """Backend call; shows the error and returns None on failure."""
    try:
        r = requests.request(method, f"{API}{path}", timeout=180,
                             headers={"X-API-Key": os.getenv("API_KEY", "")}, **kw)
        r.raise_for_status()
        return r.json()
    except requests.HTTPError as e:
        try:
            detail = e.response.json().get("detail", e.response.text)
        except Exception:
            detail = e.response.text
        st.error(f"Backend error {e.response.status_code}: {detail}")
    except requests.RequestException as e:
        st.error(f"Can't reach backend at {API}: {e}")
    return None


def open_page(page, sid=None):
    """Queue navigation; applied before the sidebar radio is built."""
    st.session_state.goto = page
    if sid:
        st.session_state.report_sid = sid


# --- navigation (apply queued jump before widget exists) ---
if "goto" in st.session_state:
    st.session_state.page = st.session_state.pop("goto")
st.sidebar.title("🎤 InterviewPilot")
page = st.sidebar.radio("Page", PAGES, key="page")


def setup_page():
    st.header("Setup")
    role = st.text_input("Role", placeholder="e.g. ML Engineer")
    jd = st.text_area("Job description", height=220)
    resume = st.file_uploader("Resume (PDF)", type=["pdf"])
    if st.button("Start interview", type="primary"):
        if not (role and jd and resume):
            st.warning("Fill in role, JD and upload a PDF resume.")
            return
        with st.spinner("Reading your resume and preparing the first question..."):
            data = call("POST", "/session/start",
                        data={"role": role, "jd_text": jd},
                        files={"resume": (resume.name, resume.getvalue(), "application/pdf")})
        if data:
            st.session_state.sid = data["session_id"]
            st.session_state.chat = [{"role": "assistant", "content": data["question"]}]
            st.session_state.done = False
            st.session_state.pop("report_sid", None)  # don't show a stale report
            open_page("Interview")
            st.rerun()


def interview_page():
    st.header("Interview")
    if "sid" not in st.session_state:
        st.info("Start a session on the Setup page first.")
        return
    chat = st.session_state.chat
    n_asked = sum(m["role"] == "assistant" for m in chat)
    st.progress(min(n_asked, TOTAL) / TOTAL, text=f"Question {min(n_asked, TOTAL)} of {TOTAL}")
    for m in chat:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])

    if st.session_state.done:
        st.success("Interview complete!")
        st.button("View report", type="primary",
                  on_click=open_page, args=("Report", st.session_state.sid))
        return

    if ans := st.chat_input("Type your answer..."):
        chat.append({"role": "user", "content": ans})
        with st.chat_message("user"):
            st.markdown(ans)
        with st.chat_message("assistant"):
            with st.spinner("Scoring your answer..."):
                data = call("POST", f"/session/{st.session_state.sid}/answer", json={"answer": ans})
        if data is None:
            chat.pop()  # let the user retry
        elif data.get("done"):
            st.session_state.done = True
        else:
            chat.append({"role": "assistant", "content": data["question"]})
        st.rerun()


def report_page():
    st.header("Report")
    sid = st.session_state.get("report_sid") or st.session_state.get("sid")
    if not sid:
        st.info("No session yet. Finish an interview or pick one from History.")
        return
    data = call("GET", f"/session/{sid}/report")
    if not data:
        return
    st.metric("Overall score", f"{data['overall']}/10" if data["overall"] is not None else "n/a")
    for i, t in enumerate(data["turns"], 1):
        with st.expander(f"Q{i} · {t['score']}/10 · {t['question'][:70]}", expanded=(i == 1)):
            st.markdown(f"**Question:** {t['question']}")
            st.markdown(f"**Your answer:** {t['answer']}")
            st.markdown(f"**Strengths:** {t['strengths']}")
            st.markdown(f"**Improve:** {t['improve']}")
            st.markdown(f"**Ideal answer:** {t['ideal_answer']}")


def history_page():
    st.header("History")
    rows = call("GET", "/history")
    if not rows:
        if rows == []:
            st.info("No interviews yet.")
        return
    for r in rows:
        c1, c2, c3, c4 = st.columns([3, 3, 1.5, 1.5])
        c1.write(r["role"])
        c2.write(time.strftime("%Y-%m-%d %H:%M", time.localtime(r["ts"])))
        c3.write(f"{r['overall_score']}/10" if r["overall_score"] is not None else "–")
        c4.button("Open", key=r["id"], on_click=open_page, args=("Report", r["id"]))


{"Setup": setup_page, "Interview": interview_page,
 "Report": report_page, "History": history_page}[page]()
