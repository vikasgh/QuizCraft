# app.py
"""
Stable version:
- No HTML form submissions (no page reloads on question-jump)
- Question number buttons use st.button(on_click=...) with emoji color prefixes
- Previous/Next use on_click callbacks (single-click)
- Session persistence to data_store.json retained
Requires: llm.py (extract_qna_with_llm), PyPDF2, streamlit
"""

import streamlit as st
import json, os, time, math
from PyPDF2 import PdfReader
from llm import extract_qna_with_llm  # ensure this exists
from llm import extract_qna_chunked 
from parser import extract_text_from_pdf_file_obj, parse_questions_and_answers_from_text

DATA_FILE = "data_store.json"

# -----------------------
# Load / Save helpers
# -----------------------
def load_data():
    if os.path.exists(DATA_FILE):
        try:
            if os.path.getsize(DATA_FILE) == 0:
                return {"files": {}, "exam_state": None}
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {"files": {}, "exam_state": None}
    return {"files": {}, "exam_state": None}

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

# -----------------------
# PDF text extractor
# -----------------------
def extract_text_from_pdf(uploaded_file):
    uploaded_file.seek(0)
    reader = PdfReader(uploaded_file)
    text_parts = []
    for page in reader.pages:
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        text_parts.append(t)
    return "\n".join(text_parts)

# -----------------------
# Navigation helpers
# -----------------------
def go_prev():
    exam = st.session_state.get("exam")
    if not exam:
        return
    if exam.get("current_q", 0) > 0:
        exam["current_q"] -= 1
        st.session_state.exam = exam
        st.session_state.data["exam_state"] = exam
        save_data(st.session_state.data)

def go_next():
    exam = st.session_state.get("exam")
    if not exam:
        return
    total = len(exam.get("questions", []))
    if exam.get("current_q", 0) < total - 1:
        exam["current_q"] += 1
        st.session_state.exam = exam
        st.session_state.data["exam_state"] = exam
        save_data(st.session_state.data)

def jump_to(idx: int):
    exam = st.session_state.get("exam")
    if not exam:
        return
    exam["current_q"] = int(idx)
    st.session_state.exam = exam
    st.session_state.data["exam_state"] = exam
    save_data(st.session_state.data)

# -----------------------
# App initialization
# -----------------------
st.set_page_config(page_title="PDF → Mock Exam", layout="wide")
st.title("📘 PDF to Mock Exam (Single User)")

if "data" not in st.session_state:
    st.session_state.data = load_data()

if "exam" not in st.session_state:
    st.session_state.exam = st.session_state.data.get("exam_state")

menu = st.sidebar.selectbox("Menu", ["Upload PDF", "History", "Create Exam", "Take Exam", "Results"])

# -----------------------
# Upload PDF
# -----------------------


if menu == "Upload PDF":
    uploaded_file = st.file_uploader("Upload PDF", type=["pdf"])
    if uploaded_file:
        st.info("Parsing PDF to extract questions & answers (deterministic parser).")
        prog = st.progress(0)

        # Extract text
        prog.progress(5)
        pdf_text = extract_text_from_pdf_file_obj(uploaded_file)

        prog.progress(20)
        # Parse deterministically
        try:
            q_list = parse_questions_and_answers_from_text(pdf_text)
        except Exception as e:
            st.error(f"Parser failed: {e}")
            q_list = []

        prog.progress(70)
        # If parser found very few questions, fallback to chunked LLM (optional)
        if len(q_list) < 100:
            st.warning("Parser returned very few questions — falling back to chunked LLM extraction.")
            # Use your chunked LLM function if configured (takes longer and costs)
            q_list = extract_qna_chunked(pdf_text, chunk_size=11000, overlap=400, progress_callback=lambda p: prog.progress(20 + int(p*0.7)))

        # Final cleanup (ensure options are strings) and save
        cleaned = []
        for i, item in enumerate(q_list, start=1):
            opts = item.get("options") or []
            opts = [str(x).strip() for x in opts if str(x).strip()]
            if len(opts) < 2:
                continue
            cleaned.append({
                "question_no": i,
                "question": item.get("question") or "",
                "options": opts,
                "correct_answer": item.get("correct_answer"),
                "explanation": item.get("explanation") or ""
            })

        filename = uploaded_file.name
        st.session_state.data.setdefault("files", {})[filename] = {
            "questions": cleaned,
            "timestamp": time.time()
        }
        save_data(st.session_state.data)
        prog.progress(100)
        prog.empty()
        st.success(f"Saved {len(cleaned)} questions from {filename}")


# -----------------------
# History
# -----------------------
elif menu == "History":
    files = st.session_state.data.get("files", {})
    if not files:
        st.info("No files uploaded yet.")
    else:
        for fname, meta in list(files.items()):
            qcount = len(meta.get("questions", []))
            ts = meta.get("timestamp")
            st.header(f"📄 {fname} — {qcount} question(s)")
            if ts:
                st.caption(f"Uploaded: {time.ctime(ts)}")

            if st.button(f"Delete entire file: {fname}", key=f"del_file_{fname}"):
                del st.session_state.data["files"][fname]
                if st.session_state.exam and st.session_state.exam.get("file") == fname:
                    st.session_state.exam = None
                    st.session_state.data["exam_state"] = None
                save_data(st.session_state.data)
                st.success(f"Deleted {fname}")
                continue

            with st.expander("View / Delete Individual Questions"):
                questions = meta.get("questions", [])
                if not questions:
                    st.write("No questions.")
                else:
                    for q in list(questions):
                        cols = st.columns([0.9, 0.1])
                        with cols[0]:
                            st.write(f"Q{q.get('question_no')}: {q.get('question')}")
                        with cols[1]:
                            if st.button("❌", key=f"delq_{fname}_{q.get('question_no')}"):
                                st.session_state.data["files"][fname]["questions"] = [
                                    x for x in st.session_state.data["files"][fname]["questions"]
                                    if x.get("question_no") != q.get("question_no")
                                ]
                                rem_qs = st.session_state.data["files"][fname]["questions"]
                                for i, qq in enumerate(rem_qs, start=1):
                                    qq["question_no"] = i
                                if st.session_state.exam and st.session_state.exam.get("file") == fname:
                                    st.session_state.exam["questions"] = [
                                        x for x in st.session_state.exam["questions"]
                                        if x.get("question_no") != q.get("question_no")
                                    ]
                                    if not st.session_state.exam["questions"]:
                                        st.session_state.exam = None
                                        st.session_state.data["exam_state"] = None
                                save_data(st.session_state.data)
                                st.success("Deleted question")

# -----------------------
# Create Exam
# -----------------------
elif menu == "Create Exam":
    files = st.session_state.data.get("files", {})
    if not files:
        st.warning("Please upload a PDF first.")
    else:
        selected_file = st.selectbox("Select PDF", list(files.keys()))
        questions_available = files[selected_file].get("questions", [])
        max_q = len(questions_available)
        if max_q == 0:
            st.warning("Selected file has no questions.")
        else:
            question_count = st.number_input("Number of questions", min_value=1, max_value=max_q, value=min(10, max_q))
            duration_min = st.number_input("Duration (minutes)", min_value=1, value=60)
            if st.button("Start Exam"):
                import random
                selected = random.sample(questions_available, question_count)
                for idx, q in enumerate(selected, start=1):
                    q["question_no"] = idx
                exam_obj = {
                    "file": selected_file,
                    "questions": selected,
                    "answers": {},
                    "start_time": time.time(),
                    "duration": duration_min * 60,
                    "current_q": 0,
                    "submitted": False
                }
                st.session_state.exam = exam_obj
                st.session_state.data["exam_state"] = exam_obj
                save_data(st.session_state.data)
                st.success("Exam started. Switch to 'Take Exam' to begin.")

# -----------------------
# Take Exam (stable)
# -----------------------
elif menu == "Take Exam":
    exam = st.session_state.get("exam")
    if not exam:
        st.info("No active exam. Create an exam first.")
    else:
        questions = exam.get("questions", [])
        total = len(questions)
        current = int(exam.get("current_q", 0))
        current = max(0, min(current, total - 1))
        exam["current_q"] = current

        # Timer & auto-submit
        elapsed = time.time() - exam["start_time"]
        remaining = exam["duration"] - elapsed
        if remaining <= 0 and not exam.get("submitted", False):
            st.warning("Time's up! Auto-submitting the exam.")
            exam["submitted"] = True
            st.session_state.data["exam_state"] = exam
            save_data(st.session_state.data)

        mins = max(0, int(remaining // 60))
        secs = max(0, int(remaining % 60))
        st.markdown(f"⏳ Time left: **{mins:02d}:{secs:02d}**")

        # Current question
        q = questions[current]
        st.subheader(f"Q{current+1}. {q.get('question')}")
        opts = q.get("options") or []

        prev_index = exam["answers"].get(q["question_no"], None)
        if prev_index is None or not (0 <= prev_index < len(opts)):
            prev_index = 0 if opts else None

        if opts:
            choice = st.radio("Options", opts, index=prev_index if prev_index is not None else 0, key=f"q_{current}")
            try:
                chosen_index = opts.index(choice)
            except ValueError:
                chosen_index = None
            exam["answers"][q["question_no"]] = chosen_index
        else:
            st.warning("⚠️ No options available for this question.")
            exam["answers"][q["question_no"]] = None

        # Navigation using on_click callbacks (single click)
        nav_cols = st.columns([1, 1, 1])
        nav_cols[0].button("⬅ Previous", on_click=go_prev, disabled=(current == 0))
        nav_cols[1].write("")  # spacer
        nav_cols[2].button("Next ➡", on_click=go_next, disabled=(current == total - 1))

        # Question tracker: colored number buttons using emoji prefix
        st.markdown("### Question Tracker")
        per_row = 10
        rows = (total + per_row - 1) // per_row
        for r in range(rows):
            cols = st.columns(per_row)
            for c in range(per_row):
                idx = r * per_row + c
                if idx >= total:
                    cols[c].write("")
                    continue
                tq = questions[idx]
                answered = (tq["question_no"] in exam["answers"]) and (exam["answers"].get(tq["question_no"]) is not None)
                is_current = (idx == current)
                # emoji color prefix
                if is_current:
                    label = f"🟢 {idx+1}"
                elif answered:
                    label = f"🔵 {idx+1}"
                else:
                    label = f"🔴 {idx+1}"
                # native Streamlit button with on_click to jump (no reload)
                if cols[c].button(label, key=f"jump_{idx}", on_click=jump_to, args=(idx,)):
                    pass  # on_click handles state update

        # Submit
        if st.button("Submit Exam"):
            exam["submitted"] = True
            st.session_state.data["exam_state"] = exam
            save_data(st.session_state.data)
            st.success("Exam submitted. View results in 'Results' tab.")

        # persist exam
        st.session_state.data["exam_state"] = exam
        st.session_state.exam = exam
        save_data(st.session_state.data)

# -----------------------
# Results
# -----------------------
elif menu == "Results":
    exam = st.session_state.get("exam")
    if not exam or not exam.get("submitted", False):
        st.info("No submitted exam to show results.")
    else:
        questions = exam.get("questions", [])
        score = 0
        detailed = []
        for q in questions:
            user_idx = exam["answers"].get(q["question_no"], None)
            opts = q.get("options") or []
            correct_idx = None
            ca = q.get("correct_answer")
            if ca is not None:
                try:
                    correct_idx = opts.index(ca)
                except Exception:
                    if isinstance(ca, str) and len(ca.strip()) <= 3:
                        lab = ca.strip().upper()
                        match = next((i for i,opt in enumerate(opts) if opt.strip().upper().startswith(lab)), None)
                        correct_idx = match
                    else:
                        match = next((i for i,opt in enumerate(opts) if str(opt).strip() == str(ca).strip()), None)
                        if match is None:
                            match = next((i for i,opt in enumerate(opts) if str(opt).strip().startswith(str(ca).strip()[:10])), None)
                        correct_idx = match
            is_correct = (user_idx is not None and correct_idx is not None and user_idx == correct_idx)
            if is_correct:
                score += 1
            detailed.append({"q": q, "user_idx": user_idx, "correct_idx": correct_idx, "is_correct": is_correct})

        st.header(f"Score: {score} / {len(questions)}")
        st.markdown("### Detailed Review")
        for item in detailed:
            q = item["q"]
            st.subheader(f"Q{q['question_no']}: {q['question']}")
            opts = q.get("options") or []
            uidx = item["user_idx"]
            cidx = item["correct_idx"]
            if uidx is None or not (0 <= uidx < len(opts)):
                st.markdown(f"**Your Answer:** ❌ Not answered")
            else:
                st.markdown(f"**Your Answer:** {opts[uidx]}")
            if cidx is None or not (0 <= cidx < len(opts)):
                st.markdown(f"**Correct Answer:** (Could not determine full option) {q.get('correct_answer')}")
            else:
                st.markdown(f"**Correct Answer:** {opts[cidx]}")
            if q.get("explanation"):
                st.markdown(f"**Explanation:** {q.get('explanation')}")
            st.markdown("---")

        if st.button("Clear submitted exam"):
            st.session_state.exam = None
            st.session_state.data["exam_state"] = None
            save_data(st.session_state.data)
            st.success("Cleared exam state. You can create a new exam now.")
