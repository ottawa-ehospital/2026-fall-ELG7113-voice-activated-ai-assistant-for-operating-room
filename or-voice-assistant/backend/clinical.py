"""Clinical catalog: names, units, LOINC codes, reference ranges, spoken forms.

Single source of truth used by seeding, the live simulator, the tools and the FHIR mapper.
"""
from typing import Optional

# --- vitals -----------------------------------------------------------------
# `ref` is (low, high); values outside are flagged L / H.
VITALS: dict[str, dict] = {
    "bp": {
        "label": "Blood pressure", "unit": "mmHg", "spoken_unit": "",
        "loinc": "85354-9", "ref": (90, 160), "ref2": (60, 100),
    },
    "hr": {
        "label": "Heart rate", "unit": "bpm", "spoken_unit": "beats per minute",
        "loinc": "8867-4", "ref": (50, 110), "ref2": None,
    },
    "spo2": {
        "label": "SpO2", "unit": "%", "spoken_unit": "percent",
        "loinc": "59408-5", "ref": (92, 100), "ref2": None,
    },
    "temp": {
        "label": "Temperature", "unit": "°C", "spoken_unit": "degrees Celsius",
        "loinc": "8310-5", "ref": (36.0, 38.0), "ref2": None,
    },
}
VITAL_ORDER = ["bp", "hr", "spo2", "temp"]

# --- labs -------------------------------------------------------------------
LABS: dict[str, dict] = {
    "hemoglobin": {"label": "Hemoglobin", "unit": "g/L", "spoken_unit": "grams per litre",
                   "loinc": "718-7", "ref": (135, 175)},
    "hematocrit": {"label": "Hematocrit", "unit": "%", "spoken_unit": "percent",
                   "loinc": "4544-3", "ref": (40, 52)},
    "platelets": {"label": "Platelets", "unit": "10⁹/L", "spoken_unit": "billion per litre",
                  "loinc": "777-3", "ref": (150, 400)},
    "inr": {"label": "INR", "unit": "", "spoken_unit": "",
            "loinc": "6301-6", "ref": (0.8, 1.2)},
    "creatinine": {"label": "Creatinine", "unit": "µmol/L", "spoken_unit": "micromoles per litre",
                   "loinc": "2160-0", "ref": (60, 110)},
    "potassium": {"label": "Potassium", "unit": "mmol/L", "spoken_unit": "millimoles per litre",
                  "loinc": "2823-3", "ref": (3.5, 5.0)},
    "glucose": {"label": "Glucose", "unit": "mmol/L", "spoken_unit": "millimoles per litre",
                "loinc": "2345-7", "ref": (3.9, 7.8)},
}
LAB_ORDER = list(LABS)

LOINC_TO_CODE = {v["loinc"]: k for k, v in {**VITALS, **LABS}.items()}
# Component codes inside the FHIR blood-pressure panel
BP_SYSTOLIC_LOINC = "8480-6"
BP_DIASTOLIC_LOINC = "8462-4"


def _out_of_range(value: float, ref: tuple) -> Optional[str]:
    if value < ref[0]:
        return "L"
    if value > ref[1]:
        return "H"
    return None


def flag_for(code: str, value: float, value2: Optional[float] = None) -> Optional[str]:
    """Return 'H', 'L' or None. For blood pressure, either number out of range counts."""
    meta = VITALS.get(code) or LABS.get(code)
    if meta is None:
        return None
    flag = _out_of_range(value, meta["ref"])
    if code == "bp" and value2 is not None and meta.get("ref2"):
        flag = flag or _out_of_range(value2, meta["ref2"])
    return flag


def format_value(code: str, value: float, value2: Optional[float] = None) -> str:
    """Compact display form, e.g. '118/74', '72', '36.6'."""
    if code == "bp":
        return f"{round(value)}/{round(value2 or 0)}"
    if code in ("hr", "spo2", "hemoglobin", "platelets", "creatinine"):
        return str(round(value))
    if code == "hematocrit":
        return f"{value:.0f}"
    if code == "inr":
        return f"{value:.1f}"
    return f"{value:.1f}"


def spoken_value(code: str, value: float, value2: Optional[float] = None) -> str:
    """Form that reads naturally through text-to-speech, e.g. '118 over 74'."""
    if code == "bp":
        return f"{round(value)} over {round(value2 or 0)}"
    return format_value(code, value, value2)


def ref_text(code: str) -> str:
    meta = LABS.get(code) or VITALS.get(code)
    low, high = meta["ref"]
    return f"{low:g}–{high:g} {meta['unit']}".strip()
