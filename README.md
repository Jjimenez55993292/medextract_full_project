# Medical Portal — AI + Data Engineering Starter

This repo bundles a full **medical text extraction workflow**: OCR a prescription PDF/image, review & correct fields, **save to SQLite**, browse patients/prescriptions, and **ask questions with RAG** over your uploads. It’s organized for **AI + Data Engineering** work—clear ETL boundaries, reproducible environment, and pluggable LLMs.

> Last updated: 2025-11-03

---

## 🗂 Project Layout

```
medextract_full_project/
├─ backend/
│  └─ src/
│     ├─ main.py                    # FastAPI app (extract + save to SQLite)
│     ├─ extractor.py               # routes to parsers
│     ├─ parser_common.py           # PDF → image (Poppler if set, else PyMuPDF)
│     ├─ parser_prescription.py     # layout-aware OCR for Medicines/Directions
│     ├─ parser_patient_details.py  # OCR for patient info
│     └─ db_utils.py                # SQLite (creates backend/medextract.db)
├─ frontend/
│  ├─ app.py                        # Streamlit main page
│  ├─ pages/
│  │  ├─ 1_🧾_Medical_Data_Extractor.py
│  │  ├─ 2_👥_View_Patient_Information.py
│  │  └─ 3_🧠_RAG_Chatbot.py
│  └─ utils/
│     └─ rag_utils.py               # FAISS + sentence-transformers + vLLM/OpenAI client
├─ .vscode/
│  └─ launch.json                   # One-click “Run both: Backend + Frontend”
├─ requirements.txt                 # All deps (backend + frontend)
└─ README.md                        # You are here
```

---

## 🚀 Quick Start (Windows / PowerShell)

```powershell
# 0) activate your venv
& C:\Environments\myenvai\Scripts\Activate.ps1

# 1) install deps
pip install -r requirements.txt

# 2) run backend (terminal 1)
cd backend\src
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload

# 3) run frontend (terminal 2)
cd ..\..\frontend
streamlit run app.py

# Health checks
# http://127.0.0.1:8000/ping   -> { "ok": true }
# Streamlit UI                -> http://localhost:8501
```

### Optional tools
- **POPPLER_PATH** for high‑quality PDF→image (pdf2image):  
  `C:\poppler-24.08.0\Library\bin`
- **TESSERACT_CMD** if Tesseract is not on PATH:  
  `C:\Program Files\Tesseract-OCR\tesseract.exe`
- **OPENAI_API_KEY** if you want cloud LLM fallback for RAG.

---

## ▶️ One‑Click in VS Code
Open the repo → **Run and Debug** → **Run both: Backend + Frontend**.  
This uses:
- Backend base URL: `http://127.0.0.1:8000`
- Frontend env: `BACKEND_API=http://127.0.0.1:8000`

---

## 🧭 UI Tour (where each screenshot goes in the README)

### 1) Home (entrypoint)
![Home](docs/screenshots/01_home.png)

Use the large buttons to jump to each workflow:
- **Medical Data Extractor** → upload prescription → review → save.
- **View Patient Information** → browse SQLite rows.
- **RAG Chatbot** → ask questions grounded in uploaded docs.

### 2) Extractor — Review & Submit
![Extractor Review](docs/screenshots/02_extractor_review.png)

- Left: the original prescription preview.  
- Right: parsed fields you can **edit before saving** (name, address, meds, directions, refill).  
- Click **Submit prescription** → writes a row into `backend/medextract.db` (table: `patients`).

### 3) View Patient Information
![Patients Table](docs/screenshots/03_patients_table.png)

- The grid reads directly from the **SQLite DB path** shown near the top.  
- Columns: `id, name, address, medicines, directions, refill, last_rx_at`.  
- If you don’t see your row, confirm the DB path matches the backend’s DB file.

### 4) RAG Chatbot (Local Index + Optional LLM)
![RAG Chatbot](docs/screenshots/04_rag_chatbot.png)

- Drop PDFs/TXT → **Build Index** (FAISS) → ask questions.  
- Toggle **Use LLM (OpenAI)** to get full‑sentence answers with citations;  
  otherwise you’ll see retrieved passages only (great for audits).

---

## 🧱 Architecture (AI + Data Engineering view)

**Ingestion → Parsing → Validation → Storage → Retrieval (RAG)**

- **Ingestion**: `parser_common.py` normalizes PDF/image pages (Poppler or PyMuPDF).  
- **Parsing**: `parser_prescription.py` + `parser_patient_details.py` (layout hints + OCR).  
- **Validation**: Streamlit review form is the human‑in‑the‑loop gate before writes.  
- **Storage**: `db_utils.py` ensures schema and idempotent inserts into SQLite.  
- **Retrieval**: `rag_utils.py` builds a FAISS index from uploaded files; answers via local model or OpenAI fallback.

> Swap in Postgres/Snowflake later by replacing `db_utils.py` and the SQL layer; the UI won’t change.

---

## ⚙️ Environment Variables

Create a `.env` (or set in your shell):

```
# Backend
BACKEND_HOST=127.0.0.1
BACKEND_PORT=8000

# OCR / PDF
POPPLER_PATH=C:\poppler-24.08.0\Library\bin
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe

# RAG / LLM
OPENAI_API_KEY=sk-...          # optional
EMBED_MODEL=sentence-transformers/all-MiniLM-L6-v2
```

---

## 🧪 Smoke Test

1. Launch backend + frontend.  
2. Go to **Medical Data Extractor**, upload the sample prescription.  
3. Ensure fields look right, click **Submit prescription**.  
4. Open **View Patient Information** and verify your new row exists.  
5. Go to **RAG Chatbot**, drop a PDF, click **Build Index**, ask a question.

---

## 🩺 Troubleshooting

- **“Saved but not in DB”** → Check the **DB path** shown on the *View Patient Information* page matches `backend/medextract.db`. Restart Streamlit after changing.  
- **Poppler not found** → Set `POPPLER_PATH`. The app will fall back to PyMuPDF, but Poppler yields sharper images for OCR.  
- **No OCR output** → Confirm `TESSERACT_CMD` and that the image preview looks readable.  
- **CORS/connection errors** → Ensure backend is on `127.0.0.1:8000` and the Streamlit sidebar shows “Backend OK”.  
- **RAG answers are short** → Increase *Max context characters* and *Max answer tokens* sliders.

---

## 📦 Data Model (SQLite)

```
CREATE TABLE IF NOT EXISTS patients (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT,
  address TEXT,
  medicines TEXT,
  directions TEXT,
  refill INTEGER,
  last_rx_at TEXT DEFAULT CURRENT_TIMESTAMP
);
```

> Tip for data engineers: add `prescriptions` as a separate table with FK to patients to support history and deduping.

---

## 🔁 Extending

- Replace OCR with **layoutlm/DocTR** for structured zones.  
- Persist embeddings to **Chroma/PGVector** instead of in‑memory FAISS.  
- Swap SQLite for **Postgres** and wire a dbt model for analytics marts.

---

## 🧑‍⚖️ Compliance Notes

- The sample data and screenshots are **demo only**.  
- If handling PHI/PII, configure **local inference**, encryption at rest, access controls, and audit logging.

---

## 📸 Asset Map (used by this README)

- `docs/screenshots/01_home.png` — Home
- `docs/screenshots/02_extractor_review.png` — Extractor Review & Submit
- `docs/screenshots/03_patients_table.png` — View Patient Information
- `docs/screenshots/04_rag_chatbot.png` — RAG Chatbot

---

## 🙌 Credits

- OCR: Tesseract + pdf2image/PyMuPDF  
- RAG: FAISS + sentence‑transformers
