"""Read-only FHIR-style endpoints over the mock hospital database."""
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

import storage
from services import fhir_service as fhir

router = APIRouter(prefix="/fhir", tags=["fhir"])


@router.get("/Patient")
def search_patients():
    return fhir.bundle([fhir.patient(p) for p in storage.list_patients()])


@router.get("/Patient/{patient_id}")
def read_patient(patient_id: str):
    row = storage.get_patient(patient_id)
    if not row:
        raise HTTPException(status_code=404, detail="Patient not found")
    return fhir.patient(row)


@router.get("/Observation")
def search_observations(
    patient: str = Query(..., description="Patient id"),
    category: Optional[str] = Query(None, description="vital-signs | laboratory"),
    code: Optional[str] = Query(None, description="LOINC code or local code (bp, hr, ...)"),
    count: int = Query(50, alias="_count", ge=1, le=500),
):
    if not storage.get_patient(patient):
        raise HTTPException(status_code=404, detail="Patient not found")
    kind = {"vital-signs": "vital", "laboratory": "lab"}.get(category or "")
    rows = storage.list_observations(patient, kind=kind, code=fhir.resolve_code(code), limit=count)
    return fhir.bundle([fhir.observation(r) for r in rows])


@router.get("/ImagingStudy")
def search_imaging(patient: str = Query(...), modality: Optional[str] = None):
    if not storage.get_patient(patient):
        raise HTTPException(status_code=404, detail="Patient not found")
    return fhir.bundle([fhir.imaging_study(s) for s in storage.list_imaging_studies(patient, modality)])


@router.get("/Procedure")
def search_procedures(patient: Optional[str] = None):
    return fhir.bundle([fhir.procedure(p) for p in storage.list_procedures(patient)])
