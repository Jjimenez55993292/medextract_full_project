
# frontend/utils/rag_utils.py
from __future__ import annotations

import os, re, glob, logging
from dataclasses import dataclass
from typing import List, Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# ---------- Optional deps (loaded lazily where possible) ----------
np = None  # filled if dense mode is enabled

# TF-IDF (default)
try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
except Exception:
    TfidfVectorizer = None  # type: ignore
    cosine_similarity = None  # type: ignore

# PDF text (optional)
try:
    from pdfminer.high_level import extract_text as pdf_extract_text
except Exception:
    pdf_extract_text = None  # type: ignore

# DOCX (optional)
try:
    import docx2txt  # noqa: F401
    _HAS_DOCX = True
except Exception:
    _HAS_DOCX = False

# CSV (optional)
try:
    import pandas as pd  # noqa: F401
    _HAS_PANDAS = True
except Exception:
    _HAS_PANDAS = False

# ---------- In-memory index ----------
_TEXTS: List[str] = []
_METAS: List[Dict[str, Any]] = []
_EMB_MATRIX = None
_EMBED = None
_VECTORIZER = None
_USING_TFIDF = True  # default

# ---------- Data structures ----------
@dataclass
class DocChunk:
    id: str
    text: str
    meta: Dict[str, Any]

# ---------- Utilities ----------
def _normalize_ws(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "")).strip()

def _read_txt(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception as e:
        logger.warning("TXT read failed %s: %s", path, e)
        return ""

def _read_pdf(path: str) -> str:
    if pdf_extract_text is None:
        logger.warning("pdfminer.six not installed; skipping PDF: %s", path)
        return ""
    try:
        return pdf_extract_text(path)
    except Exception as e:
        logger.warning("PDF read failed %s: %s", path, e)
        return ""

def _read_docx(path: str) -> str:
    if not _HAS_DOCX:
        logger.warning("docx2txt not installed; skipping DOCX: %s", path)
        return ""
    try:
        import docx2txt
        return docx2txt.process(path) or ""
    except Exception as e:
        logger.warning("DOCX read failed %s: %s", path, e)
        return ""

def _read_csv(path: str) -> str:
    if not _HAS_PANDAS:
        logger.warning("pandas not installed; skipping CSV: %s", path)
        return ""
    try:
        import pandas as pd
        df = pd.read_csv(path, dtype=str, encoding="utf-8", keep_default_na=False)
        # join as simple lines: "col1: val1 | col2: val2 ..."
        lines = []
        for _, row in df.iterrows():
            parts = [f"{c}: {row[c]}" for c in df.columns]
            lines.append(" | ".join(parts))
        return "\n".join(lines)
    except Exception as e:
        logger.warning("CSV read failed %s: %s", path, e)
        return ""

def _chunk_text(text: str, chunk_size: int = 800, chunk_overlap: int = 200) -> List[str]:
    text = _normalize_ws(text)
    if not text:
        return []
    if chunk_size <= 0:
        return [text]
    toks = text.split(" ")
    if chunk_overlap >= chunk_size:
        chunk_overlap = max(0, chunk_size // 4)
    chunks, start = [], 0
    while start < len(toks):
        end = min(len(toks), start + chunk_size)
        ch = " ".join(toks[start:end]).strip()
        if ch:
            chunks.append(ch)
        if end == len(toks):
            break
        start = max(0, end - chunk_overlap)
    return chunks

# ---------- Public: load and index ----------
def load_patient_corpus(corpus_dir: str) -> List[DocChunk]:
    """
    Loads TXT, PDF, DOCX, CSV under 'corpus_dir' (recursive) and returns pre-chunked DocChunk list.
    Skips files whose parsers are unavailable, logging a warning instead of raising.
    """
    docs: List[DocChunk] = []
    patterns = ["**/*.txt", "**/*.pdf", "**/*.docx", "**/*.csv"]
    paths: List[str] = []
    for pat in patterns:
        paths.extend(glob.glob(os.path.join(corpus_dir, pat), recursive=True))

    for p in sorted(set(paths)):
        ext = os.path.splitext(p)[1].lower()
        if ext == ".txt":
            raw = _read_txt(p)
        elif ext == ".pdf":
            raw = _read_pdf(p)
        elif ext == ".docx":
            raw = _read_docx(p)
        elif ext == ".csv":
            raw = _read_csv(p)
        else:
            continue

        if not raw:
            continue

        base = os.path.relpath(p, corpus_dir)
        for i, ch in enumerate(_chunk_text(raw)):
            docs.append(DocChunk(id=f"{base}::chunk{i+1}", text=ch, meta={"source": base, "chunk": i + 1}))

    logger.info("Loaded %d chunks from %s", len(docs), corpus_dir)
    return docs

def _ensure_embedder(model_name: Optional[str] = None):
    """
    Default: TF-IDF (no Torch). Set env RAG_DENSE=1 to try sentence-transformers.
    """
    global _EMBED, _VECTORIZER, _USING_TFIDF, np

    if _EMBED is not None or _VECTORIZER is not None:
        return

    use_dense = os.environ.get("RAG_DENSE", "0") == "1"

    if not use_dense:
        if TfidfVectorizer is None:
            raise RuntimeError("scikit-learn not installed for TF-IDF.")
        _VECTORIZER = TfidfVectorizer(stop_words="english")
        _USING_TFIDF = True
        logger.info("Using TF-IDF (RAG_DENSE=0).")
        return

    # Dense path (lazy import; requires torch stack working)
    try:
        from sentence_transformers import SentenceTransformer
        import numpy as _np
        np = _np
        name = model_name or "sentence-transformers/all-MiniLM-L6-v2"
        _EMBED = SentenceTransformer(name)
        _USING_TFIDF = False
        logger.info("Using SentenceTransformer: %s", name)
    except Exception as e:
        logger.warning("Dense embeddings unavailable (%s). Falling back to TF-IDF.", e)
        if TfidfVectorizer is None:
            raise RuntimeError("Neither sentence-transformers nor scikit-learn available.")
        _VECTORIZER = TfidfVectorizer(stop_words="english")
        _USING_TFIDF = True

def build_index(docs: List[DocChunk], chunk_size: int = 800, chunk_overlap: int = 200, model_name: Optional[str] = None) -> None:
    """
    Builds global index from DocChunks (docs should already be chunked by loader).
    """
    global _TEXTS, _METAS, _EMB_MATRIX
    _TEXTS = [d.text for d in docs]
    _METAS = [dict(d.meta, id=d.id) for d in docs]

    if not _TEXTS:
        _EMB_MATRIX = None
        logger.warning("No documents to index.")
        return

    _ensure_embedder(model_name=model_name)

    if _USING_TFIDF:
        _EMB_MATRIX = _VECTORIZER.fit_transform(_TEXTS)  # type: ignore
    else:
        assert np is not None, "numpy required for dense embeddings"
        _EMB_MATRIX = _EMBED.encode(_TEXTS, convert_to_numpy=True, show_progress_bar=False)  # type: ignore
        norms = np.linalg.norm(_EMB_MATRIX, axis=1, keepdims=True) + 1e-12
        _EMB_MATRIX = _EMB_MATRIX / norms
    logger.info("Index built with %d chunks.", len(_TEXTS))

# ---------- Search (back-compat) ----------
def _dense_topk(qvec, top_k: int) -> List[Tuple[int, float]]:
    sims = (_EMB_MATRIX @ qvec.reshape(-1, 1)).ravel()  # type: ignore
    top_k = max(1, min(top_k, sims.shape[0]))
    idxs = sims.argsort()[-top_k:][::-1]
    return [(int(i), float(sims[i])) for i in idxs]

def _tfidf_topk(query: str, top_k: int) -> List[Tuple[int, float]]:
    sims = cosine_similarity(_VECTORIZER.transform([query]), _EMB_MATRIX).ravel()  # type: ignore
    top_k = max(1, min(top_k, sims.shape[0]))
    idxs = sims.argsort()[-top_k:][::-1]
    return [(int(i), float(sims[i])) for i in idxs]

def search(*args, **kwargs) -> List[Dict[str, Any]]:
    """
    Back-compat:
      - New:   search(query, top_k=5)
      - Legacy: search(ix, query, k=5)
    """
    if not _TEXTS or _EMB_MATRIX is None:
        raise RuntimeError("Index is empty. Call build_index(...) first.")

    # Parse arguments
    if len(args) == 1 and isinstance(args[0], str):
        query = args[0]
    elif len(args) >= 2 and isinstance(args[1], str):
        # legacy: (ix, query, k=?)
        query = args[1]
    else:
        query = kwargs.get("query", "")

    top_k = kwargs.get("top_k", kwargs.get("k", 5))
    try:
        top_k = int(top_k)
    except Exception:
        top_k = 5

    query = _normalize_ws(query)
    if not query:
        return []

    if _USING_TFIDF:
        top = _tfidf_topk(query, top_k)
    else:
        assert np is not None, "numpy required for dense embeddings"
        q = _EMBED.encode([query], convert_to_numpy=True, show_progress_bar=False)[0]  # type: ignore
        q = q / (np.linalg.norm(q) + 1e-12)
        top = _dense_topk(q, top_k)

    results: List[Dict[str, Any]] = []
    for idx, score in top:
        meta = dict(_METAS[idx]) if 0 <= idx < len(_METAS) else {}
        results.append({"id": meta.get("id", f"chunk-{idx}"), "text": _TEXTS[idx], "score": float(score), "meta": meta})
    return results

def _compose_answer_snippet(question: str, contexts: List[Dict[str, Any]]) -> str:
    joined = "\n\n".join([c["text"] for c in contexts])
    used = ", ".join([c.get("id", "?") for c in contexts])
    return (
        f"Question: {question}\n\n"
        f"Best-matching information from the records:\n{joined}\n\n"
        f"(Composed locally without an LLM. Chunks used: {used})"
    )

def answer_with_context(question: str, top_k: int = 5) -> Tuple[str, List[Dict[str, Any]]]:
    ctxs = search(question, top_k=top_k)
    ans = _compose_answer_snippet(question, ctxs)
    return ans, ctxs
