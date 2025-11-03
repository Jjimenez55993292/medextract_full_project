# frontend/pages/View_Patient_Information.py
import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="View Patient Information", page_icon="🧑‍⚕️", layout="wide")
st.title("👥 View Patient Information")

# ---------- Resolve default DB path ----------
FRONTEND_DIR = Path(__file__).resolve().parents[1]          # …/frontend
PROJECT_ROOT = FRONTEND_DIR.parent                           # repo root
DEFAULT_DB = PROJECT_ROOT / "backend" / "medextract.db"
DEFAULT_SCHEMA = PROJECT_ROOT / "backend" / "db_init.sql"    # optional

DB_PATH_STR = st.text_input("DB path", value=str(DEFAULT_DB), help="Path to your SQLite DB")
db_path = Path(DB_PATH_STR).expanduser()
st.caption(f"DB: {db_path}")

# ---------- Connect with friendly errors ----------
try:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
except sqlite3.OperationalError as e:
    st.error(
        f"Could not open database file:\n{db_path}\n\n"
        "Tip: paste the absolute path to medextract.db if needed.\n"
        f"Raw error: {e}"
    )
    st.stop()

# ---------- Helpers ----------
def query_df(sql: str, params: tuple = None) -> pd.DataFrame:
    params = params or ()
    return pd.read_sql_query(sql, conn, params=params)

def _table_exists(name: str) -> bool:
    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?;", (name,))
    return cur.fetchone() is not None

def _ensure_min_schema() -> None:
    """Create minimal schema if missing; also migrate older table names."""
    with conn:
        # Create modern tables if they don't exist
        conn.execute("""
            CREATE TABLE IF NOT EXISTS patients (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name  TEXT NOT NULL,
                address    TEXT
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS prescriptions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id      INTEGER NOT NULL,
                medicines       TEXT,
                directions      TEXT,
                refill          INTEGER DEFAULT 0,
                created_at      TEXT    DEFAULT CURRENT_TIMESTAMP,
                source_filename TEXT,
                FOREIGN KEY(patient_id) REFERENCES patients(id) ON DELETE CASCADE
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_rx_patient_created ON prescriptions(patient_id, created_at);")

        # --- Migrate from older schema if present ---
        # If an old 'patient_details' exists and 'patients' is empty, copy it
        if _table_exists("patient_details"):
            has_patients_rows = conn.execute("SELECT 1 FROM patients LIMIT 1;").fetchone() is not None
            if not has_patients_rows:
                # attempt to map common columns (id, name, address variants)
                cols = [c[1] for c in conn.execute("PRAGMA table_info(patient_details);").fetchall()]
                name_col = "name" if "name" in cols else ("full_name" if "full_name" in cols else None)
                addr_col = "address" if "address" in cols else ("patient_address" if "patient_address" in cols else None)
                if name_col:
                    sql = f"INSERT INTO patients(id, full_name{', address' if addr_col else ''}) " \
                          f"SELECT id, {name_col}{', ' + addr_col if addr_col else ''} FROM patient_details;"
                    conn.execute(sql)

        # If an old 'prescription' table exists, migrate to 'prescriptions'
        if _table_exists("prescription") and not _table_exists("prescriptions"):
            conn.execute("""
                CREATE TABLE prescriptions (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    patient_id      INTEGER NOT NULL,
                    medicines       TEXT,
                    directions      TEXT,
                    refill          INTEGER DEFAULT 0,
                    created_at      TEXT    DEFAULT CURRENT_TIMESTAMP,
                    source_filename TEXT,
                    FOREIGN KEY(patient_id) REFERENCES patients(id) ON DELETE CASCADE
                );
            """)
            # try to infer column names from old table
            cols = [c[1] for c in conn.execute("PRAGMA table_info(prescription);").fetchall()]
            sel = []
            sel.append("id" if "id" in cols else "ROWID as id")
            sel.append("patient_id" if "patient_id" in cols else "patient" if "patient" in cols else "NULL as patient_id")
            sel.append("medicines" if "medicines" in cols else "medicine" if "medicine" in cols else "NULL as medicines")
            sel.append("directions" if "directions" in cols else "NULL as directions")
            sel.append("refill" if "refill" in cols else "0 as refill")
            sel.append("created_at" if "created_at" in cols else "datetime('now') as created_at")
            sel.append("source_filename" if "source_filename" in cols else "NULL as source_filename")
            conn.execute(f"INSERT INTO prescriptions({', '.join(['id','patient_id','medicines','directions','refill','created_at','source_filename'])}) "
                         f"SELECT {', '.join(sel)} FROM prescription;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_rx_patient_created ON prescriptions(patient_id, created_at);")

_ensure_min_schema()

# ---------- UI Tabs ----------
tabs = st.tabs(["Patients (latest Rx)", "All Prescriptions"])

# ---------- Patients tab ----------
with tabs[0]:
    patients_sql = """
    WITH latest_rx AS (
        SELECT patient_id, MAX(created_at) AS latest
        FROM prescriptions
        GROUP BY patient_id
    )
    SELECT
        p.id,
        p.full_name AS name,
        p.address,
        rx.medicines,
        rx.directions,
        rx.refill,
        rx.created_at AS last_rx_at
    FROM patients p
    LEFT JOIN latest_rx l
        ON l.patient_id = p.id
    LEFT JOIN prescriptions rx
        ON rx.patient_id = p.id
       AND rx.created_at = l.latest
    ORDER BY p.full_name COLLATE NOCASE;
    """
    try:
        pdf = query_df(patients_sql)
    except Exception as e:
        st.error(f"Query failed: {e}")
        st.stop()

    if pdf.empty:
        st.info("No patients found yet. Import a prescription (or run your backend extractor) to populate the DB.")
    else:
        st.dataframe(pdf, use_container_width=True, height=420)

# ---------- Prescriptions tab ----------
with tabs[1]:
    try:
        rx_df = query_df(
            """
            SELECT id, patient_id, medicines, directions, refill, created_at, source_filename
            FROM prescriptions
            ORDER BY datetime(created_at) DESC, id DESC
            """
        )
    except Exception as e:
        st.error(f"Query failed: {e}")
        st.stop()

    if rx_df.empty:
        st.info("No prescriptions found.")
    else:
        st.dataframe(rx_df, use_container_width=True, height=420)

        rx_ids = rx_df["id"].tolist()
        picked = st.selectbox("Pick a prescription row to inspect", rx_ids if rx_ids else [""], index=0)

        if picked:
            detail = query_df(
                """
                SELECT
                    rx.id,
                    rx.patient_id,
                    p.full_name AS name,
                    p.address     AS patient_address,
                    rx.medicines,
                    rx.directions,
                    rx.refill,
                    rx.created_at,
                    rx.source_filename
                FROM prescriptions rx
                JOIN patients p ON p.id = rx.patient_id
                WHERE rx.id = ?
                """,
                params=(picked,),
            )
            if not detail.empty:
                st.subheader("Prescription Detail")
                st.json(detail.to_dict(orient="records")[0], expanded=True)
            else:
                st.warning("Selected prescription not found.")

