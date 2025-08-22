# llm.py
import os
import json
import re
from dotenv import load_dotenv
import google.generativeai as genai

load_dotenv()
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-1.5-flash")

# Small helper to call the model safely and return parsed JSON (or raise)
def _call_model_and_parse(prompt: str):
    resp = model.generate_content(prompt)
    text = resp.text
    # strip ```json fences if present
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```", 2)[-1].strip()
    # Parse JSON leniently
    return json.loads(cleaned)

def _build_prompt_chunk(pdf_chunk: str):
    """
    Prompt instructing the model to extract all practice questions (MCQ with 4 options),
    answers and explanations from a chunk of PDF text. It must return a JSON array
    of objects with fields: question_no (optional), question, options (list), correct_answer, explanation.
    """
    p = f"""
You are an assistant that extracts multiple-choice practice questions from the provided text.
Return only valid multiple-choice questions found in THIS TEXT in JSON (no extra commentary).
Each item must be an object with keys:
- "question": question text
- "options": list of option strings (ideally 4 items)
- "correct_answer": either the full option text or the option label (A/B/C/D)
- "explanation": explanation text (or empty string)

Return a JSON array like:
[
  {{
    "question": "What is 2+2?",
    "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
    "correct_answer": "D",
    "explanation": "Because 2+2=4."
  }},
  ...
]

ONLY include questions that appear in the provided text. Do not invent questions.
Text to analyze:
----------------
{pdf_chunk}
----------------
"""
    return p

def _normalize_question_text(s: str) -> str:
    # Lowercase, remove extra whitespace, normalize quotes, strip punctuation at ends
    if s is None:
        return ""
    t = s.strip()
    t = t.replace("\r\n", " ").replace("\n", " ")
    t = re.sub(r'\s+', ' ', t)
    t = t.strip()
    return t.lower()

def extract_qna_with_llm(pdf_text: str):
    """
    Backwards-compatible single-call function (keeps previous contract).
    Attempts a single call; if fails or returns few questions, prefer chunked flow.
    """
    prompt = f"""
Extract practice questions and answers from the PDF text.
Return JSON array of objects: {{ "question": "...", "options": [...], "correct_answer": "...", "explanation": "..." }}
Do not add commentary or wrapper text.
PDF text:
{pdf_text[:15000]}
"""
    try:
        return _call_model_and_parse(prompt)
    except Exception:
        # Let caller handle fallback to chunked method
        raise

def extract_qna_chunked(pdf_text: str,
                        chunk_size: int = 11000,
                        overlap: int = 400,
                        max_chunks: int = 50,
                        progress_callback=None):
    """
    Splits pdf_text into overlapping chunks and calls the model for each chunk.
    Returns merged, deduplicated list of q objects: question, options, correct_answer, explanation.

    progress_callback(optional): function(percentage: int) -> None ; called with 0..100
    """
    # Sanitize and split text into chunks by character count while preserving words
    text = pdf_text.replace('\r\n', '\n').replace('\r', '\n')
    n = len(text)

    if n == 0:
        return []

    # Build chunk boundaries
    chunks = []
    start = 0
    while start < n and len(chunks) < max_chunks:
        end = start + chunk_size
        # extend end to the next newline up to some limit to avoid cutting mid-word awkwardly
        if end < n:
            # try to extend to the next newline or space within next 200 chars
            tail = text[end:end+200]
            m = re.search(r'[\r\n]', tail)
            if m:
                end = end + m.start()
            else:
                m2 = re.search(r'\s', tail)
                if m2:
                    end = end + m2.start()
        chunk_text = text[start:end]
        chunks.append(chunk_text)
        start = end - overlap  # overlap
        if start < 0:
            start = 0

    total_chunks = len(chunks)
    merged = []
    seen = set()  # normalized question text dedupe

    for i, chunk in enumerate(chunks, start=1):
        if progress_callback:
            # approximate progress by chunk index
            progress_callback(int((i-1)/total_chunks * 100))
        prompt = _build_prompt_chunk(chunk)
        try:
            arr = _call_model_and_parse(prompt)
        except Exception as e:
            # if one chunk fails, skip
            arr = []
        # arr expected list of dicts
        if not isinstance(arr, list):
            continue
        for item in arr:
            if not isinstance(item, dict):
                continue
            qtext = item.get("question") or item.get("Question") or ""
            if not qtext:
                continue
            norm = _normalize_question_text(qtext)
            if norm in seen:
                continue
            # Normalize options list to strings
            opts = item.get("options") or []
            if not isinstance(opts, list):
                opts = []
            opts = [str(x).strip() for x in opts if str(x).strip()]
            if len(opts) < 2:
                continue
            # Determine correct_answer: if short label like "A" expand to full option text if available
            ca = item.get("correct_answer")
            if isinstance(ca, str) and len(ca.strip()) <= 3:
                lab = ca.strip().upper()
                match = next((opt for opt in opts if opt.strip().upper().startswith(lab)), None)
                if match:
                    ca = match
            # Build cleaned q object
            cleaned = {
                "question": qtext.strip(),
                "options": opts,
                "correct_answer": ca,
                "explanation": item.get("explanation") or ""
            }
            seen.add(norm)
            merged.append(cleaned)

    # renumber and return
    final = []
    for idx, q in enumerate(merged, start=1):
        final.append({
            "question_no": idx,
            "question": q["question"],
            "options": q["options"],
            "correct_answer": q["correct_answer"],
            "explanation": q.get("explanation", "")
        })

    if progress_callback:
        progress_callback(100)
    return final
