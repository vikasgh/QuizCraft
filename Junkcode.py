'''
if menu == "Upload PDF":
    uploaded_file = st.file_uploader("Upload PDF", type=["pdf"])
    if uploaded_file:
        st.info("Extracting text and sending to LLM. This may take a little while for large PDFs.")
        prog = st.progress(0)

        pdf_text = extract_text_from_pdf(uploaded_file)
        prog.progress(25)

        try:
            qna = extract_qna_with_llm(pdf_text)
        except Exception as e:
            st.error(f"LLM extraction failed: {e}")
            prog.empty()
            st.stop()

        prog.progress(70)

        cleaned = []
        for q in qna:
            if not isinstance(q, dict):
                continue
            opts = q.get("options") or []
            if not isinstance(opts, list):
                continue
            opts = [str(x).strip() for x in opts if str(x).strip()]
            if len(opts) < 2:
                continue

            correct = q.get("correct_answer")
            if isinstance(correct, str) and len(correct.strip()) <= 3:
                lab = correct.strip().upper()
                match = next((opt for opt in opts if opt.strip().upper().startswith(lab)), None)
                if match:
                    correct_full = match
                else:
                    correct_full = correct
            else:
                correct_full = correct

            cleaned_q = {
                "question_no": int(q.get("question_no") or q.get("index") or 0),
                "question": str(q.get("question") or "").strip(),
                "options": opts,
                "correct_answer": correct_full,
                "explanation": q.get("explanation")
            }
            if cleaned_q["question"] and cleaned_q["options"]:
                ca = cleaned_q["correct_answer"]
                if isinstance(ca, str) and len(ca) <= 3:
                    lab = ca.strip().upper()
                    m = next((opt for opt in cleaned_q["options"] if opt.strip().upper().startswith(lab)), None)
                    if m:
                        cleaned_q["correct_answer"] = m
                if cleaned_q["correct_answer"]:
                    cleaned.append(cleaned_q)

        prog.progress(95)

        for idx, q in enumerate(cleaned, start=1):
            q["question_no"] = idx

        filename = uploaded_file.name
        st.session_state.data["files"][filename] = {"questions": cleaned, "timestamp": time.time()}
        save_data(st.session_state.data)
        prog.progress(100)
        prog.empty()
        st.success(f"Saved {len(cleaned)} questions from {filename}")

        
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

        prog.progress(80)

        # If parser found very few questions, we can fallback to chunked LLM method (optional)
        if len(q_list) < 5:
            st.warning("Parser returned very few questions — falling back to chunked LLM extraction (optional).")
            # call your existing extract_qna_chunked here if desired

        # Save into data store
        for idx, q in enumerate(q_list, start=1):
            q["question_no"] = idx

        filename = uploaded_file.name
        st.session_state.data.setdefault("files", {})[filename] = {
            "questions": q_list,
            "timestamp": time.time()
        }
        save_data(st.session_state.data)
        prog.progress(100)
        st.success(f"Saved {len(q_list)} questions from {filename}")

        


        '''