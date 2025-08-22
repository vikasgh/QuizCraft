# parser.py
import re
from PyPDF2 import PdfReader
from typing import List, Dict

def extract_text_from_pdf_file_obj(file_obj) -> str:
    """Return concatenated text for the given file-like object (Streamlit upload)."""
    # PdfReader accepts file object or path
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
    Parse questions and answers from the textbook-style PDF text.
    Returns list of dicts:
      { "question_no": int,
        "question": str,
        "options": [ "A. ...", "B. ...", "C. ...", "D. ..." ],
        "correct_answer": full option text or label (if mapping fails),
        "explanation": str (may be empty) }
    """
    lines = full_text.splitlines()

    # 1) Build answer map: find constructs like "123. Answer: A"
    ans_pairs = re.findall(r'(\d{1,4})\.\s*Answer[:\s-]*([A-D])', full_text, flags=re.IGNORECASE)
    answer_map = {int(k): v.upper() for k, v in ans_pairs}

    # 2) Locate candidate question starts by scanning for numbered lines (e.g., "123" or "123." or "123) ...")
    candidate_idxs = []
    num_pattern = re.compile(r'^\s*(\d{1,4})(?:[.\)])?\s*(.*)')
    for idx, line in enumerate(lines):
        if num_pattern.match(line):
            candidate_idxs.append(idx)

    questions = []
    # 3) For each candidate, look ahead for option labels A./A) within next N lines
    for i in candidate_idxs:
        # search window
        window_end = min(len(lines), i + 45)
        window_text = "\n".join(lines[i:window_end])
        if not re.search(r'\bA[\.\)]', window_text):
            continue

        # Extract question text (between the numeric label and A.)
        split_a = re.split(r'\bA[\.\)]', window_text, maxsplit=1)
        if len(split_a) < 2:
            continue
        q_text = split_a[0]
        # remove leading numeric label
        q_text = re.sub(r'^\s*\d{1,4}(?:[.\)]\s*)?', '', q_text).strip()
        if not q_text:
            # sometimes question text sits on following lines, fall back to joining lines until A.
            q_lines = []
            for j in range(i+1, window_end):
                if re.search(r'\bA[\.\)]', lines[j]):
                    break
                q_lines.append(lines[j].strip())
            q_text = " ".join(q_lines).strip()

        # Extract options by detecting A., B., C., D. positions in the window_text
        # We will find the positions of A/B/C/D and slice between them.
        opt_seg = split_a[1]  # text starting from just after A.
        # find positions for A/B/C/D
        posA = re.search(r'\bA[\.\)]', window_text)
        posB = re.search(r'\bB[\.\)]', window_text)
        posC = re.search(r'\bC[\.\)]', window_text)
        posD = re.search(r'\bD[\.\)]', window_text)
        positions = []
        if posA: positions.append(('A', posA.start()))
        if posB: positions.append(('B', posB.start()))
        if posC: positions.append(('C', posC.start()))
        if posD: positions.append(('D', posD.start()))
        positions.sort(key=lambda x: x[1])
        opts = []
        for idx_pos in range(len(positions)):
            lab, ppos = positions[idx_pos]
            # compute end position
            end_pos = len(window_text)
            if idx_pos+1 < len(positions):
                end_pos = positions[idx_pos+1][1]
            raw = window_text[ppos:end_pos]
            # strip label "A." or "A)"
            raw = re.sub(r'^[A-D][\.\)]\s*', '', raw).strip()
            # trim any trailing number that starts next question
            raw = re.split(r'\n\s*\d+\b', raw)[0].strip()
            opts.append(raw)
        if len(opts) >= 2:
            # attempt to get the numeric label for this question (from the line)
            mnum = num_pattern.match(lines[i])
            qno = int(mnum.group(1)) if mnum else None
            questions.append({
                "question_no": qno,
                "question": re.sub(r'\s+', ' ', q_text).strip(),
                "options": [o for o in opts],
                "correct_answer": None,
                "explanation": ""
            })

    # 4) Map answers (labels) to full option text when possible
    q_by_num = {q["question_no"]: q for q in questions if q.get("question_no")}
    for no, label in answer_map.items():
        if no in q_by_num:
            opts = q_by_num[no]["options"]
            idx = ord(label) - ord('A')
            if 0 <= idx < len(opts):
                q_by_num[no]["correct_answer"] = opts[idx]
            else:
                q_by_num[no]["correct_answer"] = label

    # 5) Return questions sorted by question_no when available
    out = sorted(questions, key=lambda x: (x.get("question_no") or 10**6))
    # re-index sequentially if you want continuous numbering
    for i, q in enumerate(out, start=1):
        q["question_no"] = i
    return out
