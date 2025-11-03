# frontend/utils/rag_utils.py
from __future__ import annotations
import os, re, glob, logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# -------- Optional parsers (guarded so the app still runs without them)
try:
    from pdfminer.high_level import extract_text as pdf_extract_text
except Exception:
    pdf_extract_text = None

try:
    import docx2txt
    _HAS_DOCX = True
except Exception:
    _HAS_DOCX = False

try:
    import pandas as pd
    _HAS_PANDAS = True
except Exception:
    _HAS_PANDAS = False

# -------- TF-IDF (CPU only)
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


@dataclass
class DocChunk:
    id: str
    text: str
    meta: Dict[str, Any]


_TEXTS: List[str] = []
_METAS: List[Dict[str, Any]] = []
_VECTORIZER: Optional[TfidfVectorizer] = None
_EMB_MATRIX = None  # scipy sparse matrix


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _chunk_text(text: str, size: int = 800, overlap: int = 200) -> List[str]:
    text = _norm_ws(text)
    if not text:
        return []
    toks = text.split(" ")
    overlap = min(overlap, max(0, size // 4))
    out, i = [], 0
    while i < len(toks):
        j = min(len(toks), i + size)
        seg = " ".join(toks[i:j]).strip()
        if seg:
            out.append(seg)
        if j == len(toks):
            break
        i = max(0, j - overlap)
    return out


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
        return pdf_extract_text(path) or ""
    except Exception as e:
        logger.warning("PDF read failed %s: %s", path, e)
        return ""


def _read_docx(path: str) -> str:
    if not _HAS_DOCX:
        logger.warning("docx2txt not installed; skipping DOCX: %s", path)
        return ""
    try:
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
        lines = []
        for _, row in df.iterrows():
            parts = [f"{c}: {row[c]}" for c in df.columns]
            lines.append(" | ".join(parts))
        return "\n".join(lines)
    except Exception as e:
        logger.warning("CSV read failed %s: %s", path, e)
        return ""


def load_patient_corpus(corpus_dir: str) -> List[DocChunk]:
    """Scan a folder for TXT/PDF/DOCX/CSV and return chunked DocChunk list."""
    patterns = ["**/*.txt", "**/*.pdf", "**/*.docx", "**/*.csv"]
    paths: List[str] = []
    for pat in patterns:
        paths.extend(glob.glob(os.path.join(corpus_dir, pat), recursive=True))

    docs: List[DocChunk] = []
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

        rel = os.path.relpath(p, corpus_dir)
        for i, ch in enumerate(_chunk_text(raw)):
            docs.append(
                DocChunk(
                    id=f"{rel}::chunk{i+1}",
                    text=ch,
                    meta={"source": rel, "chunk": i + 1},
                )
            )
    logger.info("Loaded %d chunks from %s", len(docs), corpus_dir)
    return docs


def build_index(docs: List[DocChunk]) -> None:
    """Build global TF-IDF index from DocChunks."""
    global _TEXTS, _METAS, _VECTORIZER, _EMB_MATRIX
    _TEXTS = [d.text for d in docs]
    _METAS = [dict(d.meta, id=d.id) for d in docs]

    if not _TEXTS:
        _VECTORIZER, _EMB_MATRIX = None, None
        logger.warning("No documents to index.")
        return

    # Stronger TF-IDF for large textbooks
    _VECTORIZER = TfidfVectorizer(
        stop_words="english",
        ngram_range=(1, 2),       # unigrams + bigrams
        lowercase=True,
        strip_accents="unicode",
        sublinear_tf=True,        # log-scale term frequency
        max_df=0.90,              # drop very common terms
        min_df=2,                 # drop super-rare singletons
    )
    _EMB_MATRIX = _VECTORIZER.fit_transform(_TEXTS)
    logger.info("Index built with %d chunks.", len(_TEXTS))


def _tfidf_topk(query: str, top_k: int) -> List[Tuple[int, float]]:
    sims = cosine_similarity(_VECTORIZER.transform([query]), _EMB_MATRIX).ravel()
    top_k = max(1, min(top_k, sims.shape[0]))
    idxs = sims.argsort()[-top_k:][::-1]
    return [(int(i), float(sims[i])) for i in idxs]


def search(*args, **kwargs) -> List[Dict[str, Any]]:
    """
    Back-compat:
      - New:   search(query, top_k=5)
      - Legacy: search(ix, query, k=5)
    """
    if not _TEXTS or _EMB_MATRIX is None or _VECTORIZER is None:
        raise RuntimeError("Index is empty. Call build_index(...) first.")

    # parse arguments
    if len(args) == 1 and isinstance(args[0], str):
        query = args[0]
    elif len(args) >= 2 and isinstance(args[1], str):
        query = args[1]  # legacy
    else:
        query = kwargs.get("query", "")

    query = _norm_ws(query)
    top_k = int(kwargs.get("top_k", kwargs.get("k", 5)))

    top = _tfidf_topk(query, top_k)
    results: List[Dict[str, Any]] = []
    for idx, score in top:
        meta = dict(_METAS[idx]) if 0 <= idx < len(_METAS) else {}
        results.append(
            {"id": meta.get("id", f"chunk-{idx}"), "text": _TEXTS[idx], "score": score, "meta": meta}
        )
    return results


def answer_with_context(question: str, top_k: int = 5) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Compose a stitched answer from the most similar passages.
    If similarity is too low, ask for a clearer question instead of returning noise.
    """
    hits = search(question, top_k=top_k)
    if not hits:
        return ("I couldn't find anything relevant. Try a more specific question.", [])

    best = hits[0]["score"]
    THRESH = 0.05  # adjust 0.03 (looser) .. 0.08 (stricter) as you prefer

    if best < THRESH:
        return (
            "I'm not confident there's a good match for that phrasing. "
            "Try a clearer query, e.g., 'back muscles anatomy' or 'function of the epiglottis'.",
            hits,
        )

    stitched = "\n\n".join(h["text"] for h in hits[:3])
    used = ", ".join(h["id"] for h in hits[:3])
    answer = (
        f"Question: {question}\n\n"
        f"Best-matching information:\n{stitched}\n\n"
        f"(Chunks: {used})"
    )
    return answer, hits


__all__ = [
    "DocChunk",
    "load_patient_corpus",
    "build_index",
    "search",
    "answer_with_context",
]
