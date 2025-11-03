import os
from fastapi import FastAPI, Form, UploadFile, File, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
from extractor import extract
import uuid
from db_utils import DBUtility

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"error": str(exc)})

@app.get("/ping")
def ping():
    return {"ok": True}

@app.post("/extract_from_doc")
def extract_from_doc(file: UploadFile = File(...), file_format: str = Form(...)):
    file_path = None
    try:
        content = file.file.read()
        upload_dir = os.path.join("..", "uploads")
        os.makedirs(upload_dir, exist_ok=True)
        ext = os.path.splitext(file.filename or "")[1].lower() or ".pdf"
        if ext not in [".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"]:
            ext = ".pdf"
        file_path = os.path.join(upload_dir, f"{uuid.uuid4()}{ext}")
        with open(file_path, "wb") as f:
            f.write(content)

        data = extract(file_path, file_format)
        return JSONResponse(status_code=200, content=data)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        try:
            if file_path and os.path.exists(file_path):
                os.remove(file_path)
        except Exception:
            pass

@app.post("/patient_details")
def add_new_patient(name: str = Form(...), phone: str = Form(...), vacc_status: str = Form(...),
                    med_problems: str = Form(...), has_insurance: str = Form(...)):
    db = DBUtility()
    resp = db.add_patient(name, phone, vacc_status, med_problems, has_insurance)
    status = 200 if resp.get("ok") else 500
    return JSONResponse(status_code=status, content=resp)

@app.post("/prescription")
def add_new_prescription(name: str = Form(...), address: str = Form(...), medicines: str = Form(...),
                         directions: str = Form(...), refill: str = Form(...)):
    db = DBUtility()
    resp = db.add_prescription(name, address, medicines, directions, refill)
    status = 200 if resp.get("ok") else 500
    return JSONResponse(status_code=status, content=resp)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
