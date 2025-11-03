from typing import Dict, List, Tuple
import re, os, cv2, numpy as np
from PIL import Image
import pytesseract
from parser_common import pdf_to_image_first

# If Tesseract isn't on PATH, set:
# pytesseract.pytesseract.tesseract_cmd = os.environ.get("TESSERACT_CMD", r"C:\\Program Files\\Tesseract-OCR\\tesseract.exe")

TESSERACT_CFG = "--oem 1 --psm 6"

def _preprocess(img: Image.Image):
    cv = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(cv, cv2.COLOR_BGR2GRAY)
    gray = cv2.medianBlur(gray, 3)
    binimg = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, 31, 11)
    return binimg

def _ocr_words(cv_img):
    data = pytesseract.image_to_data(cv_img, output_type=pytesseract.Output.DICT, config=TESSERACT_CFG)
    words = []
    for i in range(len(data["text"])):
        txt = (data["text"][i] or "").strip()
        if not txt: continue
        x,y,w,h = int(data["left"][i]), int(data["top"][i]), int(data["width"][i]), int(data["height"][i])
        words.append((x,y,w,h,txt))
    return words

def _ocr_lines(cv_img):
    text = pytesseract.image_to_string(cv_img, config=TESSERACT_CFG)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return [ln for ln in lines if ln]

def _find_y_marker(words, pattern: str) -> int:
    pat = re.compile(pattern, re.I)
    ys = [y for (x,y,w,h,t) in words if pat.fullmatch(t)]
    if ys: return min(ys)
    ys2 = [y for (x,y,w,h,t) in words if pat.search(t)]
    return min(ys2) if ys2 else -1

def _text_in_band(words, y_min: int, y_max: int, x_min: int = 0, x_max: int = None) -> str:
    if y_max != -1 and y_min != -1 and y_max < y_min:
        y_min, y_max = y_max, y_min
    if x_max is None:
        x_max = max((x+w) for x,y,w,h,t in words) if words else 10_000
    band = [(x,y,w,h,t) for (x,y,w,h,t) in words if (y_min == -1 or y >= y_min) and (y_max == -1 or y <= y_max)
            and x >= x_min and (x + w) <= x_max]
    band.sort(key=lambda a: (a[1], a[0]))
    lines = []; cur=[]; prev_y=None; tol=8
    for x,y,w,h,t in band:
        if prev_y is None or abs(y - prev_y) <= tol:
            cur.append((x,t)); prev_y = y if prev_y is None else (prev_y + y)//2
        else:
            cur.sort(key=lambda z: z[0]); lines.append(" ".join(tok for _,tok in cur))
            cur=[(x,t)]; prev_y=y
    if cur:
        cur.sort(key=lambda z: z[0]); lines.append(" ".join(tok for _,tok in cur))
    cleaned=[]
    for ln in lines:
        ln = re.sub(r"^\s*(Directions?)\s*:?\s*", "", ln, flags=re.I)
        ln = re.sub(r"^\s*(RX|Rx)\s*:?\s*", "", ln, flags=re.I)
        if ln.strip(): cleaned.append(ln.strip())
    return "\n".join(cleaned[:12]).strip()

def _value_after_label(lines: List[str], label: str) -> str:
    pat = re.compile(rf"\b{re.escape(label)}\s*:?\s*(.+)$", re.I)
    for ln in lines:
        m = pat.search(ln)
        if m:
            val = m.group(1).strip(" -•—:")
            val = re.sub(r"\b(Date|RX|Rx|Directions?)\s*:.*$", "", val, flags=re.I).strip()
            return val
    return ""

def parse_prescription(file_path: str) -> Dict:
    img = pdf_to_image_first(file_path) if file_path.lower().endswith(".pdf") else Image.open(file_path)
    cv_img = _preprocess(img)
    words = _ocr_words(cv_img)
    lines = _ocr_lines(cv_img)

    patient_name = _value_after_label(lines, "Name")
    patient_address = _value_after_label(lines, "Address")

    y_rx = _find_y_marker(words, r"(RX|Rx)")
    y_dir = _find_y_marker(words, r"Directions?")
    y_ref = _find_y_marker(words, r"Refill")

    medicines = ""
    directions = ""
    if y_dir != -1:
        meds_ymin = y_rx if y_rx != -1 else max(0, y_dir - 220)
        medicines = _text_in_band(words, meds_ymin, y_dir)
        directions = _text_in_band(words, y_dir, y_ref)

    if not medicines and y_dir != -1:
        medicines = _text_in_band(words, y_dir - 260, y_dir)

    if not directions:
        try:
            idx = next(i for i,l in enumerate(lines) if re.search(r"\bDirections?\b", l, re.I))
            buf=[]
            for t in lines[idx+1:]:
                if re.search(r"\bRefill\b", t, re.I): break
                buf.append(t)
            directions="\n".join(buf[:10]).strip()
        except StopIteration:
            directions=""
    refill = ""
    for ln in lines:
        m = re.search(r"\bRefill\s*[:\-]?\s*(\d+)", ln, re.I)
        if m: refill = m.group(1); break

    medicines = medicines.replace(" gram", " g")
    directions = re.sub(r"^\s*Directions?\s*:?\s*", "", directions, flags=re.I).strip()

    return {
        "patient_name": patient_name or "",
        "patient_address": patient_address or "",
        "medicines": medicines or "",
        "directions": directions or "",
        "refill": refill or "",
        "engine": "tesseract+layout",
        "source": file_path
    }
