# backend/ingest.py
from __future__ import annotations
import hashlib, sqlite3
from datetime import datetime
from typing import Optional

def norm(s: Optional[str]) -> str:
    return " ".join((s or "").strip().split()).lower()

def file_hash(bytes_or_text) -> str:
    if isinstance(bytes_or_text, str):
        data = bytes_or_text.encode("utf-8", errors="ignore")
    else:
        data = bytes_or_text
    return hashlib.sha256(data).hexdigest()

def clean_text(t: Optional[str]) -> str:
    return " ".join((t or "")
                    .replace("‘", "'").replace("’", "'")
                    .replace("|", " ")
                    .replace(" :", ":")
                    .split())

def upsert_patient_and_prescription(
    conn: sqlite3.Connection,
    full_name: str,
    address: str,
    date_of_birth: Optional[str],
    medicines_text: str,
    directions_text: str,
    refill: Optional[int],
    source_filename: Optional[str],
    source_bytes_or_text
) -> int:
    full_name_n = norm(full_name)
    address_n   = norm(address)
    dob_n       = (date_of_birth or "").strip()

    with conn:
        conn.execute(
            """
            INSERT INTO patients (full_name, date_of_birth, address)
            VALUES (?, ?, ?)
            ON CONFLICT(full_name, COALESCE(date_of_birth, ''), COALESCE(address, ''))
            DO UPDATE SET address=excluded.address
            """,
            (full_name_n, dob_n, address_n)
        )

        patient_id_row = conn.execute(
            """
            SELECT id FROM patients
            WHERE full_name=? AND COALESCE(date_of_birth,'')=? AND COALESCE(address,'')=?
            """,
            (full_name_n, dob_n, address_n)
        ).fetchone()
        if not patient_id_row:
            raise RuntimeError("Failed to resolve patient id after upsert.")
        patient_id = int(patient_id_row[0])

        shash = file_hash(source_bytes_or_text)

        cur = conn.execute(
            """
            INSERT INTO prescriptions
                (patient_id, medicines, directions, refill, source_filename, source_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                clean_text(medicines_text),
                clean_text(directions_text),
                int(refill) if refill is not None else None,
                source_filename,
                shash,
                datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            )
        )
        return int(cur.lastrowid)
