"""SQLite connection + schema. One short-lived connection per call keeps it thread-safe."""
import sqlite3
from contextlib import contextmanager
from typing import Iterator

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id          TEXT PRIMARY KEY,
    mrn         TEXT NOT NULL,
    given       TEXT NOT NULL,
    family      TEXT NOT NULL,
    birth_date  TEXT NOT NULL,          -- YYYY-MM-DD
    sex         TEXT NOT NULL,          -- male | female | other
    blood_type  TEXT,
    weight_kg   REAL,
    allergies   TEXT NOT NULL DEFAULT '[]',   -- JSON list
    medications TEXT NOT NULL DEFAULT '[]',   -- JSON list
    history     TEXT NOT NULL DEFAULT '[]'    -- JSON list
);

CREATE TABLE IF NOT EXISTS procedures (
    id              TEXT PRIMARY KEY,
    patient_id      TEXT NOT NULL REFERENCES patients(id),
    name            TEXT NOT NULL,
    surgeon         TEXT NOT NULL,
    anesthesiologist TEXT NOT NULL,
    scrub_nurse     TEXT NOT NULL,
    room            TEXT NOT NULL,
    start_time      TEXT NOT NULL,      -- ISO-8601 UTC
    status          TEXT NOT NULL       -- in-progress | completed
);

-- Vitals and labs share one table (like FHIR Observation).
CREATE TABLE IF NOT EXISTS observations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id     TEXT NOT NULL REFERENCES patients(id),
    kind           TEXT NOT NULL,       -- vital | lab
    code           TEXT NOT NULL,       -- bp | hr | spo2 | temp | hemoglobin | ...
    value          REAL NOT NULL,       -- for bp: systolic
    value2         REAL,                -- for bp: diastolic
    flag           TEXT,                -- H | L | NULL
    effective_time TEXT NOT NULL        -- ISO-8601 UTC
);
CREATE INDEX IF NOT EXISTS idx_obs_lookup
    ON observations(patient_id, kind, code, effective_time DESC);

CREATE TABLE IF NOT EXISTS imaging_studies (
    id          TEXT PRIMARY KEY,
    patient_id  TEXT NOT NULL REFERENCES patients(id),
    modality    TEXT NOT NULL,          -- CT | XR | MRI | US
    description TEXT NOT NULL,
    study_time  TEXT NOT NULL,          -- ISO-8601 UTC
    slice_count INTEGER NOT NULL,
    impression  TEXT
);

CREATE TABLE IF NOT EXISTS instruments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    procedure_id    TEXT NOT NULL REFERENCES procedures(id),
    name            TEXT NOT NULL,
    category        TEXT NOT NULL,      -- robotic | equipment
    status          TEXT NOT NULL,      -- ready | in_use | attention | fault
    detail          TEXT NOT NULL,
    uses_remaining  INTEGER,
    keywords        TEXT NOT NULL,      -- comma-separated spoken aliases
    updated_at      TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def is_empty() -> bool:
    with get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 0
