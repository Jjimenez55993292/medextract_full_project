PRAGMA foreign_keys = ON;

DELETE FROM prescriptions
WHERE rowid NOT IN (
  SELECT MIN(rowid)
  FROM prescriptions
  GROUP BY patient_id, medicines, directions, COALESCE(refill, -1)
);
