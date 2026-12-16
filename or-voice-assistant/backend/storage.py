"""Persistence layer: plain functions over SQLite. Routers and services never write SQL.

Everything returns plain dicts (JSON columns already decoded) so callers stay DB-agnostic.
"""
import json
from datetime import datetime, timezone
from typing import Optional

import clinical
import db


def _patient(row) -> dict:
    d = dict(row)
    for key in ("allergies", "medications", "history"):
        d[key] = json.loads(d[key])
    return d


def get_patient(patient_id: str) -> Optional[dict]:
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
    return _patient(row) if row else None


def list_patients() -> list[dict]:
    with db.get_conn() as conn:
        rows = conn.execute("SELECT * FROM patients ORDER BY id").fetchall()
    return [_patient(r) for r in rows]


def get_active_procedure(patient_id: str) -> Optional[dict]:
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM procedures WHERE patient_id = ? ORDER BY start_time DESC LIMIT 1",
            (patient_id,),
        ).fetchone()
    return dict(row) if row else None


def list_procedures(patient_id: Optional[str] = None) -> list[dict]:
    sql, args = "SELECT * FROM procedures", ()
    if patient_id:
        sql, args = sql + " WHERE patient_id = ?", (patient_id,)
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(sql + " ORDER BY start_time DESC", args).fetchall()]


def list_observations(
    patient_id: str, kind: Optional[str] = None, code: Optional[str] = None, limit: Optional[int] = None
) -> list[dict]:
    """Newest first."""
    sql, args = "SELECT * FROM observations WHERE patient_id = ?", [patient_id]
    if kind:
        sql, args = sql + " AND kind = ?", args + [kind]
    if code:
        sql, args = sql + " AND code = ?", args + [code]
    sql += " ORDER BY effective_time DESC, id DESC"
    if limit:
        sql, args = sql + " LIMIT ?", args + [limit]
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def latest_lab_per_code(patient_id: str) -> list[dict]:
    """The most recent result for each lab test."""
    seen, out = set(), []
    for row in list_observations(patient_id, kind="lab"):
        if row["code"] not in seen:
            seen.add(row["code"])
            out.append(row)
    return out


def add_observation(
    patient_id: str, kind: str, code: str, value: float, value2: Optional[float] = None,
    when: Optional[datetime] = None,
) -> None:
    when = when or datetime.now(timezone.utc)
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO observations (patient_id, kind, code, value, value2, flag, effective_time) "
            "VALUES (?,?,?,?,?,?,?)",
            (patient_id, kind, code, value, value2, clinical.flag_for(code, value, value2),
             when.astimezone(timezone.utc).isoformat(timespec="seconds")),
        )


def list_imaging_studies(patient_id: str, modality: Optional[str] = None) -> list[dict]:
    """Newest first."""
    sql, args = "SELECT * FROM imaging_studies WHERE patient_id = ?", [patient_id]
    if modality:
        sql, args = sql + " AND modality = ?", args + [modality]
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(sql + " ORDER BY study_time DESC", args).fetchall()]


def get_imaging_study(study_id: str) -> Optional[dict]:
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM imaging_studies WHERE id = ?", (study_id,)).fetchone()
    return dict(row) if row else None


def list_instruments(procedure_id: str) -> list[dict]:
    with db.get_conn() as conn:
        rows = conn.execute("SELECT * FROM instruments WHERE procedure_id = ? ORDER BY id", (procedure_id,)).fetchall()
    return [dict(r) for r in rows]
