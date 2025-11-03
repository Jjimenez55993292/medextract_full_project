
import os, sqlite3
from typing import Dict, Optional, List

DB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "medextract.db"))
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

def _connect():
    con = sqlite3.connect(DB_PATH, timeout=5)
    con.execute("PRAGMA foreign_keys = ON;")
    return con

def _cols(con, table: str) -> List[str]:
    return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]

def _ensure_column(con, table: str, coldef: str):
    name = coldef.split()[0]
    if name not in _cols(con, table):
        con.execute(f"ALTER TABLE {table} ADD COLUMN {coldef};")

def _ensure_unique_index(con, idx: str, table: str, cols: str):
    con.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {idx} ON {table} ({cols});")

def _migrate():
    with _connect() as con:
        cur = con.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS patient(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );""")
        cur.execute("""CREATE TABLE IF NOT EXISTS prescription(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            address TEXT,
            medicines TEXT,
            directions TEXT,
            refill TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );""")
        con.commit()

        for col in ["address TEXT", "phone TEXT", "vacc_status TEXT", "med_problems TEXT", "has_insurance TEXT"]:
            _ensure_column(con, "patient", col)
        _ensure_column(con, "prescription", "patient_id INTEGER")
        con.commit()

        _ensure_unique_index(con, "ux_patient_name_address", "patient", "name, address")
        con.commit()

        cur.execute("""
            INSERT OR IGNORE INTO patient(name, address)
            SELECT COALESCE(name,''), COALESCE(address,'')
            FROM prescription
            WHERE COALESCE(name,'')<>''
            GROUP BY COALESCE(name,''), COALESCE(address,'');
        """)
        con.commit()

        cur.execute("""
            UPDATE prescription SET patient_id = (
                SELECT id FROM patient p
                WHERE p.name = COALESCE(prescription.name,'')
                  AND COALESCE(p.address,'') = COALESCE(prescription.address,'')
                LIMIT 1
            )
            WHERE patient_id IS NULL;
        """)
        con.commit()

class DBUtility:
    def __init__(self):
        _migrate()

    def _get_patient_id(self, name: str, address: Optional[str]):
        name = (name or '').strip()
        address = (address or '').strip()
        if not name:
            return None
        with _connect() as con:
            row = con.execute(
                "SELECT id FROM patient WHERE name=? AND COALESCE(address,'')=COALESCE(?, '')",
                (name, address)
            ).fetchone()
            return row[0] if row else None

    def upsert_patient(self, name: str, address: Optional[str] = None, phone: Optional[str] = None,
                       vacc_status: Optional[str] = None, med_problems: Optional[str] = None,
                       has_insurance: Optional[str] = None) -> Dict:
        name = (name or '').strip()
        address = (address or '').strip()
        try:
            with _connect() as con:
                cur = con.cursor()
                cur.execute(
                    "INSERT OR IGNORE INTO patient(name, address, phone, vacc_status, med_problems, has_insurance) VALUES (?,?,?,?,?,?)",
                    (name, address, phone, vacc_status, med_problems, has_insurance)
                )
                con.commit()
                cur.execute(
                    """UPDATE patient
                           SET phone = COALESCE(NULLIF(?,''), phone),
                               vacc_status = COALESCE(NULLIF(?,''), vacc_status),
                               med_problems = COALESCE(NULLIF(?,''), med_problems),
                               has_insurance = COALESCE(NULLIF(?,''), has_insurance),
                               address = COALESCE(NULLIF(?,''), address)
                         WHERE name=? AND COALESCE(address,'')=COALESCE(?, '')""",                    (phone or '', vacc_status or '', med_problems or '', has_insurance or '',
                     address or '', name, address)
                )
                con.commit()
                pid = self._get_patient_id(name, address)
                return {"ok": True, "patient_id": pid}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def add_patient(self, name: str, phone: str, vacc_status: str, med_problems: str, has_insurance: str) -> Dict:
        return self.upsert_patient(name=name, address='', phone=phone,
                                   vacc_status=vacc_status, med_problems=med_problems,
                                   has_insurance=has_insurance)

    def add_prescription(self, name: str, address: str, medicines: str, directions: str, refill: str) -> Dict:
        try:
            up = self.upsert_patient(name=name, address=address or '')
            if not up.get('ok'):
                return up
            pid = up.get('patient_id')
            if not pid:
                return {"ok": False, "error": "Could not resolve patient_id"}
            with _connect() as con:
                cur = con.cursor()
                cur.execute(
                    "INSERT INTO prescription(patient_id, name, address, medicines, directions, refill) VALUES (?,?,?,?,?,?)",
                    (pid, name.strip(), (address or '').strip(), medicines, directions, refill)
                )
                con.commit()
            return {"ok": True, "patient_id": pid}
        except Exception as e:
            return {"ok": False, "error": str(e)}
