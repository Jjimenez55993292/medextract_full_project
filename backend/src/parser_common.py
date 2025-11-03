import os, io
from PIL import Image
import fitz  # PyMuPDF
from pdf2image import convert_from_path

POPPLER_PATH = os.environ.get("POPPLER_PATH")

def pdf_to_image_first(pdf_path: str) -> Image.Image:
    # Try Poppler (best), else PyMuPDF
    try:
        if POPPLER_PATH:
            pages = convert_from_path(pdf_path, dpi=300, poppler_path=POPPLER_PATH)
        else:
            pages = convert_from_path(pdf_path, dpi=300)
        if pages:
            return pages[0]
    except Exception:
        pass
    doc = fitz.open(pdf_path)
    pg = doc[0]
    pix = pg.get_pixmap(dpi=300)
    return Image.open(io.BytesIO(pix.tobytes("png")))
