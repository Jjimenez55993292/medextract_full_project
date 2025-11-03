from typing import Dict, List
import re, os
from PIL import Image
import pytesseract
from parser_common import pdf_to_image_first

# pytesseract.pytesseract.tesseract_cmd = os.environ.get("TESSERACT_CMD", r"C:\\Program Files\\Tesseract-OCR\\tesseract.exe")

def _ocr_lines(img):
    text = pytesseract.image_to_string(img)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return [ln for ln in lines if ln]

def parse_patient_details(file_path: str) -> Dict:
    img = pdf_to_image_first(file_path) if file_path.lower().endswith(".pdf") else Image.open(file_path)
    lines = _ocr_lines(img) if img else []

    name = ""
    phone = ""
    vacc = ""
    problems = ""
    has_ins = ""

    for ln in lines:
        m = re.search(r"(Patient Information|Name)[:\s]+(.+)", ln, re.I)
        if m and not name: name = m.group(2).strip()
        m = re.search(r"(Home phone|Phone)[:\s]+([\(\)\d\-\s]+)", ln, re.I)
        if m and not phone: phone = m.group(2).strip()
        m = re.search(r"(Hepatitis\s*B.*)\s*[:\s]+(Immune|Yes|No|[A-Za-z]+)", ln, re.I)
        if m and not vacc: vacc = m.group(2).strip()
        m = re.search(r"(Medical Problems|List any Medical Problems.*)\s*[:\s]*(.*)", ln, re.I)
        if m and not problems:
            p = m.group(2).strip()
            if p: problems = p
        m = re.search(r"(Do you have medical insurance\?)\s*(Yes|No)", ln, re.I)
        if m and not has_ins: has_ins = m.group(2).strip()

    return {
        "patient_name": name,
        "phone_no": phone,
        "vaccination_status": vacc,
        "medical_problems": problems,
        "has_insurance": has_ins,
        "engine": "tesseract"
    }
