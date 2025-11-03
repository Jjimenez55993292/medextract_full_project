# scripts/dedupe_sqlite.py
import sys, sqlite3

def main(db_path: str):
    conn = sqlite3.connect(db_path)
    with conn:
        conn.execute(
            """
DELETE FROM prescriptions
WHERE rowid NOT IN (
  SELECT MIN(rowid)
  FROM prescriptions
  GROUP BY patient_id, medicines, directions, COALESCE(refill, -1)
);
            """
        )
    print("Deduplication complete.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/dedupe_sqlite.py <db_path>")
        raise SystemExit(2)
    main(sys.argv[1])
