# frontend/pages/3_🧠_RAG_Chatbot.py
import os
import sys
import textwrap
import streamlit as st

# --- Make ../utils importable regardless of working dir ---
THIS_DIR = os.path.dirname(__file__)
FRONTEND_DIR = os.path.abspath(os.path.join(THIS_DIR, ".."))
UTILS_DIR = os.path.join(FRONTEND_DIR, "utils")
if UTILS_DIR not in sys.path:
    sys.path.insert(0, UTILS_DIR)

from rag_utils import load_patient_corpus, build_index, search, answer_with_context  # TF-IDF RAG

# ---------- Page setup ----------
st.set_page_config(page_title="RAG Chatbot (LLM Optional)", page_icon="🧠", layout="wide")
st.title("🧠 RAG Chatbot (Local Index + Optional LLM)")
st.caption("Upload files, build the index, then ask any question. Toggle LLM mode for full-sentence answers.")

# ---------- Sidebar: LLM settings ----------
with st.sidebar:
    st.subheader("LLM Settings")
    st.write("Use OpenAI for answering with the retrieved context (RAG).")
    use_llm = st.toggle("Use LLM (OpenAI)", value=False, help="If off, you'll get a snippet-based answer.")
    default_key = os.environ.get("OPENAI_API_KEY", "")
    api_key = st.text_input("OPENAI_API_KEY", value=default_key, type="password")
    model_name = st.text_input("Model", value=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))
    max_ctx_chars = st.slider("Max context characters", 2000, 20000, 8000, 500,
                              help="Retrieval context passed to the LLM (trimmed if longer).")
    max_answer_tokens = st.slider("Max answer tokens (approx.)", 256, 2048, 512, 64)

# ---------- Upload & build ----------
name_or_dir = st.text_input(
    "Patient name (exact or LIKE) or a local folder path",
    value="%",
    help="If you type a real folder path, files there will be indexed."
)

uploads = st.file_uploader(
    "Add files (PDF/DOCX/TXT/CSV)",
    type=["pdf", "docx", "txt", "csv"],
    accept_multiple_files=True
)

colA, colB = st.columns([1,1])
with colA:
    build_clicked = st.button("Build / Rebuild Index", type="primary")
with colB:
    if st.button("Clear Index"):
        for k in ["__rag_ready__", "__chunks_info__"]:
            st.session_state.pop(k, None)
        st.success("Index cleared.")

def _persist_uploads_save_and_load_docs(files):
    """Save uploaded files to a temp folder and return DocChunks via load_patient_corpus()."""
    tmpdir = os.path.join(FRONTEND_DIR, ".rag_uploads")
    os.makedirs(tmpdir, exist_ok=True)
    saved = []
    for f in files or []:
        try:
            path = os.path.join(tmpdir, f.name)
            with open(path, "wb") as out:
                out.write(f.read())
            saved.append(path)
        except Exception as e:
            st.warning(f"Skipped {f.name}: {e}")
    docs = load_patient_corpus(tmpdir)
    return docs, saved

if build_clicked:
    with st.spinner("Building index..."):
        docs = []
        # 1) On-disk folder, if provided
        if os.path.isdir(name_or_dir):
            docs.extend(load_patient_corpus(name_or_dir))
        # 2) Uploaded files -> saved to temp, then parsed/chunked
        new_docs, saved_paths = _persist_uploads_save_and_load_docs(uploads)
        docs.extend(new_docs)

        try:
            build_index(docs)  # global TF-IDF index
            st.session_state["__rag_ready__"] = True
            st.session_state["__chunks_info__"] = len(docs)
            st.success(f"Indexed {len(docs)} chunks.")
            if saved_paths:
                with st.expander("Saved uploads (temp)", expanded=False):
                    for p in saved_paths:
                        st.code(p)
        except Exception as e:
            st.error(f"Index build failed: {type(e).__name__}: {e}")

if st.session_state.get("__rag_ready__"):
    st.caption(f"Index ready. Chunks: {st.session_state.get('__chunks_info__', 'unknown')}.")
else:
    st.caption("No index yet. Upload files and click Build / Rebuild Index.")

st.divider()

# ---------- Question box ----------
q = st.text_input("Your question", value="", placeholder="Ask anything about your uploaded content...")
top_k = st.slider("Retrieve top-k passages", 3, 15, 6, 1)
show_passages = st.checkbox("Show retrieved passages", value=True)

# ---------- LLM client (lazy) ----------
def call_openai_llm(prompt: str, api_key: str, model: str, max_tokens: int) -> str:
    """
    Calls OpenAI (chat.completions) if available, else raises RuntimeError.
    """
    if not api_key:
        raise RuntimeError("Missing OPENAI_API_KEY.")
    try:
        # OpenAI Python SDK v1.x style
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a careful medical/technical assistant. Use only the provided context to answer. If unsure, say you are unsure and suggest what to upload or ask next."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        # Try legacy API just in case (older environments)
        try:
            import openai as _openai
            _openai.api_key = api_key
            resp = _openai.ChatCompletion.create(
                model=model,
                messages=[
                    {"role": "system", "content": "You are a careful medical/technical assistant. Use only the provided context to answer. If unsure, say you are unsure and suggest what to upload or ask next."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=max_tokens,
            )
            return resp["choices"][0]["message"]["content"].strip()
        except Exception as e2:
            raise RuntimeError(f"OpenAI call failed: {e2}") from e

def make_rag_prompt(question: str, contexts: list[dict], limit_chars: int) -> str:
    # Compose a compact context block from retrieved chunks
    parts = []
    used = []
    total = 0
    for h in contexts:
        cid = h.get("id", "")
        txt = h.get("text", "")
        src = f"[{cid}]"
        snippet = f"{src}\n{txt}\n"
        if total + len(snippet) > limit_chars:
            # trim the last one to fit
            remain = max(0, limit_chars - total)
            snippet = snippet[:remain]
        parts.append(snippet)
        used.append(cid)
        total += len(snippet)
        if total >= limit_chars:
            break

    context_block = "\n\n".join(parts).strip()
    instructions = textwrap.dedent(f"""
    You are given a user question and a set of retrieved passages (the CONTEXT).
    - Answer ONLY using the CONTEXT. If the answer is not in context, say you cannot find it and suggest a better query.
    - Be concise and clear.
    - If the user asks for a list (e.g., 'all the back muscles'), return a clean bullet list.
    - Include key names/values if they appear (e.g., medication, dosage, dates).
    """).strip()

    prompt = f"{instructions}\n\nQUESTION:\n{question}\n\nCONTEXT:\n{context_block}\n\nAnswer:"
    return prompt

# ---------- Answering ----------
if st.button("Answer"):
    if not st.session_state.get("__rag_ready__"):
        st.error("Build the index first.")
    elif not q.strip():
        st.info("Type a question.")
    else:
        try:
            # Retrieve
            hits = search(q, top_k=top_k)
            if show_passages:
                st.subheader("Top passages")
                for i, h in enumerate(hits, 1):
                    with st.expander(f"{i}. {h['meta'].get('id','')} (score={h['score']:.3f})", expanded=(i == 1)):
                        st.write(h["text"])

            # If LLM is off, use your stitched snippet answer
            if not use_llm:
                st.subheader("Answer")
                stitched_answer, _ = answer_with_context(q, top_k=top_k)
                st.write(stitched_answer)
            else:
                # LLM mode: build prompt from top contexts
                prompt = make_rag_prompt(q, hits, limit_chars=max_ctx_chars)
                try:
                    llm_text = call_openai_llm(prompt, api_key=api_key, model=model_name, max_tokens=max_answer_tokens)
                    st.subheader("LLM Answer")
                    st.write(llm_text)
                    with st.expander("Debug: sent prompt", expanded=False):
                        st.code(prompt)
                except Exception as e:
                    st.error(f"LLM call failed: {e}")
                    st.info("Falling back to snippet-based answer.")
                    stitched_answer, _ = answer_with_context(q, top_k=top_k)
                    st.write(stitched_answer)

        except Exception as e:
            st.error(f"Search/Answer failed: {type(e).__name__}: {e}")
