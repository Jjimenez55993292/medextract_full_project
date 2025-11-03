# frontend/pages/1_🧾_Medical_Data_Extractor.py
import os
import json
import requests
import streamlit as st
from typing import Optional, Tuple

st.title("🧾 Medical Data Extractor")

# ---- Backend URL (editable) ----
API_URL = os.environ.get("BACKEND_API", "http://127.0.0.1:8000")
API_URL = st.sidebar.text_input("Backend API", value=API_URL).strip()

# Optional: POPPLER path for Windows PDF preview (set in env or sidebar)
DEFAULT_POPPLER = os.environ.get("POPPLER_PATH", "")
POPPLER_PATH = st.sidebar.text_input("Poppler path (optional for PDF preview)", value=DEFAULT_POPPLER)

# ---- Health check ----
ping_ok = False
try:
    r = requests.get(f"{API_URL}/ping", timeout=5)
    ping_ok = bool(r.ok)
except Exception as e:
    st.sidebar.error(f"Backend unreachable: {e.__class__.__name__}: {e}")
else:
    if ping_ok:
        st.sidebar.success("Backend OK")
    else:
        st.sidebar.warning(f"Ping failed: {getattr(r, 'status_code', 'unknown')}")

# ----------------------------
# Helpers
# ----------------------------
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
PDF_EXTS = {".pdf"}

def _ext_of(name: Optional[str]) -> str:
    return os.path.splitext(name or "")[1].lower()

def _persist_upload(file) -> Tuple[Optional[bytes], Optional[str], Optional[str]]:
    """
    Save uploaded file (bytes + name + ext) in session so it persists after reruns.
    """
    if "uploaded_preview" not in st.session_state:
        st.session_state.uploaded_preview = None
        st.session_state.uploaded_name = None
        st.session_state.uploaded_ext = None

    if file is not None:
        st.session_state.uploaded_preview = file.getvalue()
        st.session_state.uploaded_name = file.name
        st.session_state.uploaded_ext = _ext_of(file.name)

    return (
        st.session_state.uploaded_preview,
        st.session_state.uploaded_name,
        st.session_state.uploaded_ext,
    )

def _show_preview_left(bytes_or_none: Optional[bytes], name: Optional[str], ext: Optional[str]) -> None:
    """
    Show preview in the left column:
      - Images: st.image
      - PDFs: render first page with pdf2image (Poppler required for Windows)
    """
    if not bytes_or_none or not ext:
        return

    if ext in IMAGE_EXTS:
        st.image(bytes_or_none, caption=name or "Uploaded image", use_column_width=True)
        return

    if ext in PDF_EXTS:
        # Lazy import so the rest of the app works even if pdf2image isn't installed.
        try:
            from pdf2image import convert_from_bytes
        except Exception as e:
            st.info(f"PDF selected: {name}. Install 'pdf2image' and Poppler to preview inline. ({e})")
            return

        try:
            # If POPPLER_PATH is empty, pdf2image will try system path
            kwargs = {}
            if POPPLER_PATH.strip():
                kwargs["poppler_path"] = POPPLER_PATH.strip()
            pages = convert_from_bytes(bytes_or_none, **kwargs)
            if pages:
                st.image(pages[0], caption=f"{name} (page 1)", use_column_width=True)
            else:
                st.info(f"PDF selected: {name}. Unable to render a preview page.")
        except Exception as e:
            st.warning(f"Preview unavailable for {name}: {e}")
        return

    st.warning(f"Unsupported file type: {ext}")

# ----------------------------
# UI
# ----------------------------
doc_type = st.radio("Select type", ["prescription", "patient_details"], horizontal=True)

uploaded = st.file_uploader(
    "Upload a document (PDF or image)",
    type=["pdf", "png", "jpg", "jpeg", "tif", "tiff"]
)

preview_bytes, preview_name, preview_ext = _persist_upload(uploaded)

# ----------------------------
# Extract
# ----------------------------
extract_col1, extract_col2 = st.columns([1, 3])
with extract_col1:
    extract_clicked = st.button("Extract", type="primary", disabled=not bool(preview_bytes))
with extract_col2:
    if not preview_bytes:
        st.caption("Upload a PDF or image to enable extraction.")

if extract_clicked and preview_bytes:
    filename = preview_name or "upload"
    content_type = "application/octet-stream"
    files = {"file": (filename, preview_bytes, content_type)}
    data = {"file_format": doc_type}
    try:
        resp = requests.post(f"{API_URL}/extract_from_doc", files=files, data=data, timeout=120)
        payload = resp.json()
    except Exception as e:
        st.error(f"Extraction error: {e.__class__.__name__}: {e}")
        st.stop()

    if resp.ok:
        st.session_state["extracted"] = payload
        st.success("Extracted! Review below and submit to DB.")
    else:
        st.error("Backend error")
        try:
            st.code(json.dumps(payload, indent=2))
        except Exception:
            st.code(getattr(resp, "text", ""))

# ----------------------------
# Review & Submit
# ----------------------------
data = st.session_state.get("extracted")
if data:
    st.subheader("Review & Submit")

    # Two-column layout: preview on the left, form on the right
    col_preview, col_form = st.columns([1, 1])

    with col_preview:
        _show_preview_left(preview_bytes, preview_name, preview_ext)

    with col_form:
        if doc_type == "prescription":
            name = st.text_input("Name", value=data.get("patient_name", ""))
            address = st.text_input("Address", value=data.get("patient_address", ""))
            medicines = st.text_area("Medicines", value=data.get("medicines", ""))
            directions = st.text_area("Directions", value=data.get("directions", ""))
            refill = st.text_input("Refill", value=data.get("refill", ""))

            if st.button("Submit prescription", type="primary"):
                try:
                    resp = requests.post(
                        f"{API_URL}/prescription",
                        data={
                            "name": name,
                            "address": address,
                            "medicines": medicines,
                            "directions": directions,
                            "refill": refill,
                        },
                        timeout=60,
                    )
                    payload = resp.json()
                except Exception as e:
                    st.error(f"Submit failed: {e.__class__.__name__}: {e}")
                    st.stop()

                if resp.ok and payload:
                    st.success("Saved to DB")
                    st.session_state.pop("extracted", None)
                else:
                    st.error("DB error")
                    try:
                        st.code(json.dumps(payload, indent=2))
                    except Exception:
                        st.code(getattr(resp, "text", ""))

        else:  # patient_details
            name = st.text_input("Name", value=data.get("patient_name", ""))
            phone = st.text_input("Phone", value=data.get("phone_no", ""))
            vacc_status = st.text_input("HepB vaccination status", value=data.get("vaccination_status", ""))
            med_problems = st.text_area("Medical Problems", value=data.get("medical_problems", ""))
            has_insurance = st.text_input("Has insurance?", value=data.get("has_insurance", ""))

            if st.button("Submit patient details", type="primary"):
                try:
                    resp = requests.post(
                        f"{API_URL}/patient_details",
                        data={
                            "name": name,
                            "phone": phone,
                            "vacc_status": vacc_status,
                            "med_problems": med_problems,
                            "has_insurance": has_insurance,
                        },
                        timeout=60,
                    )
                    payload = resp.json()
                except Exception as e:
                    st.error(f"Submit failed: {e.__class__.__name__}: {e}")
                    st.stop()

                if resp.ok and payload:
                    st.success("Saved to DB")
                    st.session_state.pop("extracted", None)
                else:
                    st.error("DB error")
                    try:
                        st.code(json.dumps(payload, indent=2))
                    except Exception:
                        st.code(getattr(resp, "text", ""))
