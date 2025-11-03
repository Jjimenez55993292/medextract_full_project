PRAGMA foreign_keys = ON;

-- Patients: one canonical row per person
CREATE TABLE IF NOT EXISTS patients (
  id            INTEGER PRIMARY KEY,
  full_name     TEXT NOT NULL,
  date_of_birth TEXT,
  address       TEXT,
  -- Use a compound unique key; if you don't have DOB, leave it NULL.
  UNIQUE(full_name, COALESCE(date_of_birth, ''), COALESCE(address, ''))
);

CREATE INDEX IF NOT EXISTS idx_patients_name ON patients(full_name);

-- Prescriptions: link to patient, prevent duplicate re-imports via source_hash
CREATE TABLE IF NOT EXISTS prescriptions (
  id              INTEGER PRIMARY KEY,
  patient_id      INTEGER NOT NULL,
  medicines       TEXT NOT NULL,
  directions      TEXT,
  refill          INTEGER,
  created_at      TEXT DEFAULT (datetime('now')),
  source_filename TEXT,
  source_hash     TEXT UNIQUE,
  FOREIGN KEY(patient_id) REFERENCES patients(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_rx_patient ON prescriptions(patient_id);
