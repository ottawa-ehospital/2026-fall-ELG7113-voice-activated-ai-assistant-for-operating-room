from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

import config
import storage
from models import CaseInfo, PatientBanner, ProcedureInfo

router = APIRouter(tags=["case"])


@router.get("/case", response_model=CaseInfo)
def get_case():
    """The patient and operation currently shown in the header banner."""
    patient = storage.get_patient(config.ACTIVE_PATIENT_ID)
    procedure = storage.get_active_procedure(config.ACTIVE_PATIENT_ID)
    if not patient or not procedure:
        raise HTTPException(status_code=404, detail="No active case. Run: python seed.py")
    born = datetime.fromisoformat(patient["birth_date"]).date()
    today = datetime.now(timezone.utc).date()
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    return CaseInfo(
        patient=PatientBanner(
            id=patient["id"], name=f"{patient['given']} {patient['family']}", mrn=patient["mrn"], age=age,
            sex=patient["sex"], blood_type=patient["blood_type"], allergies=patient["allergies"],
        ),
        procedure=ProcedureInfo(**{k: procedure[k] for k in ProcedureInfo.model_fields}),
        server_time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
