"""Maps the relational mock data to FHIR R4-shaped JSON (Patient, Observation, ImagingStudy, Procedure).

This is a read-only, minimal FHIR facade, not a certified server: enough to show how the same
tools could sit on top of a real hospital FHIR endpoint by replacing `storage`.
"""
from typing import Optional

import clinical

LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
INTERP = "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"
DICOM = "http://dicom.nema.org/resources/ontology/DCM"
DICOM_MODALITY = {"CT": "CT", "XR": "DX", "MRI": "MR", "US": "US"}
UCUM_UNITS = {"mmHg": "mm[Hg]", "bpm": "/min", "°C": "Cel", "10⁹/L": "10*9/L"}


def _qty(value: float, unit: str) -> dict:
    return {"value": value, "unit": unit, "system": UCUM, "code": UCUM_UNITS.get(unit, unit or "1")}


def patient(row: dict) -> dict:
    return {
        "resourceType": "Patient",
        "id": row["id"],
        "identifier": [{"system": "urn:hospital:mrn", "value": row["mrn"]}],
        "name": [{"family": row["family"], "given": [row["given"]]}],
        "gender": row["sex"],
        "birthDate": row["birth_date"],
    }


def observation(row: dict) -> dict:
    code = row["code"]
    meta = clinical.VITALS.get(code) or clinical.LABS[code]
    res: dict = {
        "resourceType": "Observation",
        "id": f"obs-{row['id']}",
        "status": "final",
        "category": [{"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/observation-category",
            "code": "vital-signs" if row["kind"] == "vital" else "laboratory",
        }]}],
        "code": {"coding": [{"system": LOINC, "code": meta["loinc"], "display": meta["label"]}]},
        "subject": {"reference": f"Patient/{row['patient_id']}"},
        "effectiveDateTime": row["effective_time"],
    }
    if code == "bp":
        res["component"] = [
            {"code": {"coding": [{"system": LOINC, "code": clinical.BP_SYSTOLIC_LOINC, "display": "Systolic blood pressure"}]},
             "valueQuantity": _qty(row["value"], "mmHg")},
            {"code": {"coding": [{"system": LOINC, "code": clinical.BP_DIASTOLIC_LOINC, "display": "Diastolic blood pressure"}]},
             "valueQuantity": _qty(row["value2"], "mmHg")},
        ]
    else:
        res["valueQuantity"] = _qty(row["value"], meta["unit"])
    if row["flag"]:
        res["interpretation"] = [{"coding": [{"system": INTERP, "code": row["flag"]}]}]
    return res


def imaging_study(row: dict) -> dict:
    return {
        "resourceType": "ImagingStudy",
        "id": row["id"],
        "status": "available",
        "subject": {"reference": f"Patient/{row['patient_id']}"},
        "started": row["study_time"],
        "modality": [{"system": DICOM, "code": DICOM_MODALITY.get(row["modality"], row["modality"])}],
        "description": row["description"],
        "numberOfInstances": row["slice_count"],
        "note": [{"text": row["impression"]}] if row.get("impression") else [],
    }


def procedure(row: dict) -> dict:
    return {
        "resourceType": "Procedure",
        "id": row["id"],
        "status": row["status"],
        "code": {"text": row["name"]},
        "subject": {"reference": f"Patient/{row['patient_id']}"},
        "performedPeriod": {"start": row["start_time"]},
        "performer": [
            {"function": {"text": "surgeon"}, "actor": {"display": row["surgeon"]}},
            {"function": {"text": "anesthesiologist"}, "actor": {"display": row["anesthesiologist"]}},
            {"function": {"text": "scrub nurse"}, "actor": {"display": row["scrub_nurse"]}},
        ],
        "location": {"display": row["room"]},
    }


def bundle(resources: list[dict]) -> dict:
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "total": len(resources),
        "entry": [{"fullUrl": f"{r['resourceType']}/{r['id']}", "resource": r} for r in resources],
    }


def resolve_code(value: Optional[str]) -> Optional[str]:
    """Accept either a LOINC code ('85354-9', optionally 'http://loinc.org|85354-9') or a local code ('bp')."""
    if not value:
        return None
    value = value.split("|")[-1]
    return clinical.LOINC_TO_CODE.get(value, value)
