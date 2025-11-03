# backend/db_bootstrap.py
from __future__ import annotations

import os
import sys
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

# ------------------------------------------------------------
# 1) Decide on ONE absolute path for the DB (env override OK)
#    export/set MEDEXTRACT_DB to override if you want.
# ------------------------------------------------------------
def get_db_path() -> Path:
    env = os.getenv("MEDEXTRACT_DB", "").strip()
    if env:
        return Path(env).expanduser().resolve()

    # Default: backend/medextract.db (absolute)
    return (Path(__file__).resolve().parent / "medextract.db").resolve()


DB_PATH: Path = get_db_path()


# ------------------------------------------------------------
# 2) Schema (idempotent)
# ------------------------------------------------------------
SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS patients (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name  TEXT NOT NULL,
    address    TEXT NOT NULL,
    UNIQUE (full_name, address)
);

CREATE TABLE IF NOT EXISTS prescriptions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id   INTEGER NOT NULL,
    medicines    TEXT NOT NULL,
    directions   TEXT NOT NULL,
    refill       INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE
);
"""


# ------------------------------------------------------------
# 3) Low-level helpers
# ------------------------------------------------------------
def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def ensure_schema() -> None:
    with connect() as c:
        c.executescript(SCHEMA_SQL)


def count_rows(table: str) -> Optional[int]:
    try:
        with connect() as c:
            return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except Exception:
        return None


# ------------------------------------------------------------
# 4) Domain helpers you can call from FastAPI or Streamlit
# ------------------------------------------------------------
def upsert_patient(full_name: str, address: str) -> int:
    """Insert patient if new; return patient id."""
    ensure_schema()
    with connect() as c:
        c.execute(
            "INSERT OR IGNORE INTO patients(full_name, address) VALUES(?, ?)",
            (full_name, address),
        )
        pid = c.execute(
            "SELECT id FROM patients WHERE full_name=? AND address=?",
            (full_name, address),
        ).fetchone()[0]
        return pid


@dataclass
class SaveRxResult:
    ok: bool
    patient_id: Optional[int]
    rx_id: Optional[int]
    db_path: str
    error: Optional[str] = None


def save_prescription(
    *,
    name: str,
    address: str,
    medicines: str,
    directions: str,
    refill: int = 0,
) -> SaveRxResult:
    """
    Upserts patient then inserts a prescription. Returns created IDs.
    """
    try:
        ensure_schema()
        with connect() as c:
            # upsert/find patient
            c.execute(
                "INSERT OR IGNORE INTO patients(full_name, address) VALUES(?, ?)",
                (name, address),
            )
            pid = c.execute(
                "SELECT id FROM patients WHERE full_name=? AND address=?",
                (name, address),
            ).fetchone()[0]

            cur = c.execute(
                "INSERT INTO prescriptions(patient_id, medicines, directions, refill) "
                "VALUES (?,?,?,?)",
                (pid, medicines, directions, int(refill)),
            )
            rx_id = cur.lastrowid
        return SaveRxResult(True, pid, rx_id, str(DB_PATH))
    except Exception as e:
        return SaveRxResult(False, None, None, str(DB_PATH), error=str(e))


def db_info() -> dict:
    """Small dict with path & row counts—useful for UI debug banners."""
    ensure_schema()
    return {
        "db_path": str(DB_PATH),
        "patients": count_rows("patients"),
        "prescriptions": count_rows("prescriptions"),
    }


# ------------------------------------------------------------
# 5) CLI usage so you can run this *before* anything else.
#    Examples:
#      python backend/db_bootstrap.py --probe
#      python backend/db_bootstrap.py --seed "Maria Sharapova" "9 tennis court..." "Lialda 2.4g" "Prednisone..." 2
# ------------------------------------------------------------
def _print_info():
    info = db_info()
    print(f"DB: {info['db_path']}")
    print(f"patients={info['patients']}  prescriptions={info['prescriptions']}")


def _seed(argv: list[str]):
    if len(argv) < 5:
        print(
            "Usage: --seed <name> <address> <medicines> <directions> [refill]",
            file=sys.stderr,
        )
        sys.exit(2)
    name, address, meds, dirs = argv[1:5]
    refill = int(argv[5]) if len(argv) > 5 else 0
    res = save_prescription(
        name=name, address=address, medicines=meds, directions=dirs, refill=refill
    )
    if res.ok:
        print(
            f"Saved OK: patient_id={res.patient_id}, rx_id={res.rx_id}, db={res.db_path}"
        )
    else:
        print(f"Save failed: {res.error} (db={res.db_path})", file=sys.stderr)
        sys.exit(1)
    _print_info()


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] in {"--probe", "--info"}:
        ensure_schema()
        _print_info()
    elif args[0] == "--seed":
        ensure_schema()
        _seed(args)
    else:
        print("Usage:\n  --probe | --info\n  --seed <name> <address> <medicines> <directions> [refill]")
        sys.exit(2)
