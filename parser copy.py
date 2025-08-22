# parser.py
import re
from PyPDF2 import PdfReader
from typing import List, Dict

def extract_text_from_pdf_file_obj(file_obj) -> str:
    """Given a file-like object (Streamlit uploaded file or local path opened), return concatenated text."""
    # If file_obj is a path string, use PdfReader(path). If file_obj is a BytesIO-like, pass directly.
    reader = PdfReader(file_obj)
    pages = []
    for p in reader.pages:
        try:
            pages.append(p.extract_text() or "")
        except Exception:
            pages.append("")
    return "\n".join(pages)

def parse_questions_and_answers_from_text(full_text: str) -> List[Dict]:
    """
    Returns a list of dicts:
      { "question_no": int,
        "question": str,
        "options": [ "A. ...", "B. ...", "C. ...", "D. ..." ],
        "correct_answer": "full option text" or "A"/"B" if mapping failed,
        "explanation": str }
    """
    # 1) find practice questions and answers sections
    m_pract = re.search(r'(?i)(practice questions)', full_text)
    m_answers = re.search(r'(?i)\banswers\b', full_text)

    if m_pract:
        start_idx = m_pract.start()
    else:
        start_idx = 0

    if m_answers:
        practice_text = full_text[start_idx:m_answers.start()]
        answers_text = full_text[m_answers.end():]
    else:
        practice_text = full_text[start_idx:]
        answers_text = ""

    # 2) split practice_text into question chunks using regex that finds lines like '1. ' at start
    q_chunks = re.split(r'\n(?=\s*\d+\.\s)', practice_text)

    questions = []
    for chunk in q_chunks:
        m = re.match(r'\s*(\d+)\.\s*(.*)', chunk, flags=re.DOTALL)
        if not m:
            continue
        qno = int(m.group(1))
        body = m.group(2).strip()

        # Extract options by finding A. ... B. ... C. ... D.
        # We will split on newline before capital-letter-dot (A. B. etc)
        split_opts = re.split(r'\n(?=[A-D]\.)', body)
        if len(split_opts) >= 2:
            # first part is question text (before A.)
            q_text = split_opts[0].strip()
            opts = []
            for o in split_opts[1:]:
                # strip leading label and gather text until next question or end
                o_clean = re.sub(r'^[A-D]\.\s*', '', o, count=1).strip()
                # remove trailing next-question numbering if it slipped in
                o_clean = re.split(r'\n\s*\d+\.\s', o_clean)[0].strip()
                opts.append(o_clean)
        else:
            # Fallback: try inline A. B. pattern
            q_text = body
            opts = []
            m_inline = re.findall(r'([A-D]\.\s*[^A-D]+)(?=(?:[A-D]\.|\Z))', body, flags=re.DOTALL)
            for mo in m_inline:
                mo_clean = re.sub(r'^[A-D]\.\s*', '', mo, count=1).strip()
                opts.append(mo_clean)

        questions.append({
            "question_no": qno,
            "question": q_text,
            "options": opts
        })

    # 3) parse answers_text: look for "1. Answer: A" and following Explanation:
    answers_map = {}
    if answers_text:
        # split around lines that start with digits and . Answer:
        parts = re.split(r'\n(?=\s*\d+\.\s*Answer:)', answers_text, flags=re.IGNORECASE)
        for p in parts:
            m = re.match(r'\s*(\d+)\.\s*Answer:\s*([A-D])\.?\s*(.*)', p, flags=re.IGNORECASE|re.DOTALL)
            if m:
                no = int(m.group(1))
                label = m.group(2).upper()
                tail = m.group(3).strip()
                # capture Explanation: ... until next numbered answer
                em = re.search(r'Explanation:\s*(.*)', tail, flags=re.IGNORECASE|re.DOTALL)
                expl = em.group(1).strip() if em else ""
                answers_map[no] = {"label": label, "explanation": expl}
            else:
                # try a simpler line form "1. Answer: A" without immediate tail
                m2 = re.match(r'\s*(\d+)\.\s*Answer:\s*([A-D])', p, flags=re.IGNORECASE)
                if m2:
                    no = int(m2.group(1)); label = m2.group(2).upper()
                    em = re.search(r'Explanation:\s*(.*)', p, flags=re.IGNORECASE|re.DOTALL)
                    expl = em.group(1).strip() if em else ""
                    answers_map[no] = {"label": label, "explanation": expl}

    # 4) attach correct answer full text by mapping label -> option index
    for q in questions:
        no = q["question_no"]
        opts = q.get("options", [])
        ansinfo = answers_map.get(no)
        correct_full = None
        if ansinfo and opts:
            lab = ansinfo.get("label")
            idxmap = {"A":0,"B":1,"C":2,"D":3}
            if lab in idxmap and idxmap[lab] < len(opts):
                correct_full = opts[idxmap[lab]]
            else:
                # if label present but not mapable, store label
                correct_full = lab
        q["correct_answer"] = correct_full
        q["explanation"] = ansinfo.get("explanation","") if ansinfo else ""

    # 5) sort by question_no and return
    questions_sorted = sorted([q for q in questions if q.get("options")], key=lambda x: x["question_no"])
    # re-sequence question_no to 1..N if you want consistent numbering
    for i,q in enumerate(questions_sorted, start=1):
        q["question_no"] = i

    return questions_sorted
