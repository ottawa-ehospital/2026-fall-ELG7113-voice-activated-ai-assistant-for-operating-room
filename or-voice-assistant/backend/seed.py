"""Mock hospital dataset. Run `python seed.py` to (re)create it, `--no-images` to skip PNGs.

All times are relative to `now`, so the demo case always looks live.
"""
import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from typing import Optional

import clinical
import config
import db
from services import phantom_service

PROCEDURE_ID = "proc-001"

STUDIES = [
    # id, modality, description, days_ago, slices, impression
    ("study-ct-abdpel", "CT", "CT abdomen and pelvis with contrast", 3, 8,
     "Synthetic demo finding: focal wall thickening of the sigmoid colon. No free fluid."),
    ("study-ct-chest", "CT", "CT chest without contrast", 21, 8,
     "Synthetic demo finding: small 6 mm right lower lobe nodule, stable. No effusion."),
    ("study-xr-chest", "XR", "Chest X-ray, PA view", 1, 1,
     "Synthetic demo finding: clear lung fields. Normal cardiac silhouette."),
]

INSTRUMENTS = [
    # name, category, status, detail, uses_remaining, keywords
    ("Insufflator", "equipment", "ready", "CO2 pressure 12 mmHg, flow 3 L/min", None,
     "insufflator,insufflation,co2,gas"),
    ("Camera and endoscope", "equipment", "ready", "30° scope, white balance OK", None,
     "camera,scope,endoscope,video"),
    ("Monopolar curved scissors (Arm 1)", "robotic", "in_use", "Engaged on Arm 1", 14,
     "scissors,monopolar,arm 1,arm one"),
    ("Fenestrated bipolar forceps (Arm 2)", "robotic", "in_use", "Engaged on Arm 2", 22,
     "forceps,bipolar,fenestrated,arm 2,arm two"),
    ("Large needle driver (Arm 3)", "robotic", "ready", "Parked, tip clean", 9,
     "needle driver,driver,arm 3,arm three"),
    ("Linear stapler", "robotic", "attention", "2 of 3 reloads fired, 1 reload remaining", 1,
     "stapler,staple,stapling,linear"),
    ("Vessel sealer", "robotic", "ready", "Calibrated, 8 seals remaining", 8,
     "sealer,vessel,sealing"),
    ("Electrosurgical unit", "equipment", "ready", "Cut 30 W, coag 40 W", None,
     "electrosurgical,cautery,bovie,esu,diathermy"),
]


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _clear(conn) -> None:
    for table in ("instruments", "observations", "imaging_studies", "procedures", "patients"):
        conn.execute(f"DELETE FROM {table}")


def _vital_series(now: datetime, start: datetime) -> list[tuple]:
    rng = random.Random(42)
    rows = []
    sys_, hr, spo2, temp = 124.0, 74.0, 99.0, 36.4
    t = start
    while t <= now - timedelta(minutes=1):
        sys_ = min(max(sys_ + rng.uniform(-4, 4), 100), 145)
        dia = sys_ * 0.62 + rng.uniform(-3, 3)
        hr = min(max(hr + rng.uniform(-3, 3), 58), 95)
        spo2 = min(max(spo2 + rng.uniform(-0.6, 0.5), 96), 100)
        temp = min(max(temp + rng.uniform(-0.05, 0.08), 36.0), 37.2)
        rows.append((t, sys_, dia, hr, spo2, temp))
        t += timedelta(minutes=5)
    # Pin the two most recent readings so the demo script is predictable.
    rows[-2:] = [
        (now - timedelta(minutes=7), 121, 76, 74, 99, 36.5),
        (now - timedelta(minutes=2), 118, 74, 72, 98, 36.6),
    ]
    return rows


def seed(now: Optional[datetime] = None, images: bool = True) -> None:
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(minutes=107)
    db.init_db()
    with db.get_conn() as conn:
        _clear(conn)
        conn.execute(
            "INSERT INTO patients VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("pt-001", "MRN-0048213", "Daniel", "Whitaker", "1968-03-14", "male", "A positive", 84.5,
             json.dumps(["Penicillin (rash)", "Latex (mild)"]),
             json.dumps(["Lisinopril 20 mg daily", "Metformin 1000 mg twice daily", "Aspirin 81 mg daily"]),
             json.dumps(["Hypertension", "Type 2 diabetes", "Appendectomy (2004)"])),
        )
        conn.execute(
            "INSERT INTO patients VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("pt-002", "MRN-0051977", "Priya", "Nair", "1975-11-02", "female", "O negative", 66.0,
             json.dumps([]), json.dumps(["Levothyroxine 75 mcg daily"]), json.dumps(["Hypothyroidism"])),
        )
        conn.execute(
            "INSERT INTO procedures VALUES (?,?,?,?,?,?,?,?,?)",
            (PROCEDURE_ID, "pt-001", "Robotic-assisted sigmoid colectomy", "Dr. Elena Marsh",
             "Dr. Kwame Boateng", "R. Okafor", "OR 4", _iso(start), "in-progress"),
        )

        for t, sys_, dia, hr, spo2, temp in _vital_series(now, start):
            for code, v1, v2 in (("bp", sys_, dia), ("hr", hr, None), ("spo2", spo2, None), ("temp", temp, None)):
                conn.execute(
                    "INSERT INTO observations (patient_id, kind, code, value, value2, flag, effective_time) "
                    "VALUES (?,?,?,?,?,?,?)",
                    ("pt-001", "vital", code, round(v1, 1), None if v2 is None else round(v2, 1),
                     clinical.flag_for(code, v1, v2), _iso(t)),
                )

        labs = {"hemoglobin": 108, "hematocrit": 33, "platelets": 245, "inr": 1.0,
                "creatinine": 88, "potassium": 4.1, "glucose": 8.9}
        for code, value in labs.items():
            conn.execute(
                "INSERT INTO observations (patient_id, kind, code, value, value2, flag, effective_time) "
                "VALUES (?,?,?,?,?,?,?)",
                ("pt-001", "lab", code, value, None, clinical.flag_for(code, value), _iso(start - timedelta(minutes=40))),
            )

        for sid, modality, desc, days_ago, slices, impression in STUDIES:
            conn.execute(
                "INSERT INTO imaging_studies VALUES (?,?,?,?,?,?,?)",
                (sid, "pt-001", modality, desc, _iso(now - timedelta(days=days_ago, hours=2)), slices, impression),
            )

        for name, cat, status, detail, uses, kw in INSTRUMENTS:
            conn.execute(
                "INSERT INTO instruments (procedure_id, name, category, status, detail, uses_remaining, keywords, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (PROCEDURE_ID, name, cat, status, detail, uses, kw, _iso(now)),
            )

    if images:
        for i, (sid, modality, desc, _d, slices, _imp) in enumerate(STUDIES):
            folder = config.IMAGE_DIR / sid
            if not (folder / f"{slices - 1:02d}.png").exists():
                phantom_service.generate_study(folder, modality, desc, slices, seed=100 + i * 50)
            elif not (folder / "volume.json").exists():
                phantom_service.generate_volume(folder, modality, desc)  # upgrade an older install


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the mock hospital database")
    parser.add_argument("--no-images", action="store_true", help="skip generating synthetic PNGs")
    args = parser.parse_args()
    seed(images=not args.no_images)
    print(f"Seeded {config.DB_PATH}")
