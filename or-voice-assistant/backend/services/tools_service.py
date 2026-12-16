"""The assistant's tools.

Each tool reads from the database and returns BOTH the sentence to speak and the data to show.
The LLM only chooses which tool to call; it never writes clinical values. Every number the
surgeon hears or sees comes straight from the database, so the model cannot hallucinate them.
"""
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Literal, Optional

from pydantic import BaseModel, Field

import clinical
import config
import storage
from models import (
    Display, ImagingDisplay, InfoDisplay, InfoRow, InstrumentRow, InstrumentsDisplay, LabRow, LabsDisplay,
    StudyInfo, UiContext, ViewCommand, VitalPanel, VitalReading, VitalsDisplay, VolumeInfo,
)
from services import formatting as fmt
from services.intent_service import NUMBER_WORDS


@dataclass
class ToolResult:
    speech: str
    display: Optional[Display] = None
    ok: bool = True
    view: Optional[ViewCommand] = None


# --- argument schemas (also used to build the LLM tool definitions) ------------------------


class VitalsArgs(BaseModel):
    vital: Literal["bp", "hr", "spo2", "temp", "all"] = Field(
        "all", description="bp=blood pressure, hr=heart rate/pulse, spo2=oxygen saturation, temp=temperature, all=every vital")
    which: Literal["latest", "previous"] = Field(
        "latest", description="'latest' is the most recent reading; 'previous' is the one before it")


class ImagingArgs(BaseModel):
    modality: Literal["CT", "XR", "MRI", "US", "any"] = Field(
        "any", description="CT scan, XR=X-ray, MRI, US=ultrasound, or any")
    which: Literal["latest", "previous"] = Field("latest", description="Most recent study, or the one before it")


class ScrollArgs(BaseModel):
    direction: Literal["next", "previous", "first", "last", "goto"] = Field(
        description="goto = jump to the slice number given in slice_number")
    count: int = Field(1, ge=1, le=20, description="How many slices to move (for next/previous)")
    slice_number: int = Field(0, ge=0, le=999, description="1-based slice number, only for direction 'goto'")


class ViewArgs(BaseModel):
    action: Literal["rotate", "zoom", "reset", "plane", "volume", "flat", "orient", "cutaway"] = Field(
        description="rotate=turn the 3D model; zoom=zoom in/out; reset=default camera; plane=show one cross-section "
                    "(axial/coronal/sagittal); volume=show the 3D model; flat=back to the plain 2D slice viewer; "
                    "orient=look from a side (front/back/left/right/top/bottom); cutaway=toggle the cut-away view")
    spin: Literal["left", "right", "up", "down", "none"] = Field(
        "none", description="Direction to rotate (action=rotate)")
    zoom: Literal["in", "out", "none"] = Field("none", description="Zoom direction (action=zoom)")
    degrees: int = Field(0, ge=0, le=360, description="Rotation angle in degrees; 0 means the default of 30")
    steps: int = Field(1, ge=1, le=6, description="How many zoom steps (each is 1.4x)")
    plane: Literal["axial", "coronal", "sagittal", "none"] = Field(
        "none", description="Cross-section plane (action=plane). axial=top-down slice, coronal=front-to-back, sagittal=side-to-side")
    side: Literal["front", "back", "left", "right", "top", "bottom", "none"] = Field(
        "none", description="Viewing side (action=orient)")


class ProcedureArgs(BaseModel):
    field: Literal["start_time", "elapsed", "name", "team", "room", "all"] = Field(
        "all", description="start_time=when it began, elapsed=how long it has been running, name=which procedure, team=staff, room")


class InstrumentArgs(BaseModel):
    instrument: str = Field("", description="Instrument or equipment name in the user's words (e.g. 'stapler'). Empty for all.")


class LabArgs(BaseModel):
    test: Literal["hemoglobin", "hematocrit", "platelets", "inr", "creatinine", "potassium", "glucose", "all"] = "all"


class PatientInfoArgs(BaseModel):
    field: Literal["allergies", "blood_type", "weight", "age", "medications", "history", "summary"] = "summary"


# --- helpers ----------------------------------------------------------------------------

SPOKEN_LABEL = {"bp": "blood pressure", "hr": "heart rate", "spo2": "oxygen saturation", "temp": "temperature"}
MODALITY_NAME = {"CT": "CT", "XR": "X-ray", "MRI": "MRI", "US": "ultrasound"}
STATUS_PHRASE = {"ready": "is ready", "in_use": "is in use", "attention": "needs attention", "fault": "has a fault"}


def _patient_id() -> str:
    return config.ACTIVE_PATIENT_ID


def _seconds_since(iso: str, now: datetime) -> float:
    return (now - fmt.parse_iso(iso)).total_seconds()


def _reading(row: dict, now: datetime) -> VitalReading:
    t = fmt.parse_iso(row["effective_time"])
    return VitalReading(
        value_text=clinical.format_value(row["code"], row["value"], row["value2"]),
        time_text=fmt.clock(t),
        age_text=fmt.age((now - t).total_seconds()),
        flag=row["flag"],
    )


def _spoken_with_unit(code: str, row: dict) -> str:
    unit = clinical.VITALS.get(code, clinical.LABS.get(code))["spoken_unit"]
    return f"{clinical.spoken_value(code, row['value'], row['value2'])}{' ' + unit if unit else ''}"


def _flag_words(flag: Optional[str]) -> str:
    return {"H": "high", "L": "low"}.get(flag or "", "")


def _volume_info(study_id: str) -> Optional[VolumeInfo]:
    """3D voxel grid for the study, if one was generated/provided (see phantom_service.generate_volume)."""
    meta = config.IMAGE_DIR / study_id / "volume.json"
    try:
        d = json.loads(meta.read_text())
        return VolumeInfo(url=f"/api/images/{study_id}/volume.bin", width=d["width"], height=d["height"], depth=d["depth"])
    except (OSError, ValueError, KeyError):
        return None


def _imaging_display(study: dict, slice_index: int, now: datetime) -> ImagingDisplay:
    t = fmt.parse_iso(study["study_time"])
    n = study["slice_count"]
    return ImagingDisplay(
        study=StudyInfo(
            id=study["id"], modality=study["modality"], description=study["description"],
            time_text=f"{fmt.short_date(t)}, {fmt.clock(t)}", age_text=fmt.age((now - t).total_seconds()),
            impression=study.get("impression"),
        ),
        slice_index=slice_index, slice_count=n,
        image_urls=[f"/api/images/{study['id']}/{i:02d}.png" for i in range(n)],
        volume=_volume_info(study["id"]),
    )


# --- tools ------------------------------------------------------------------------------


def get_vitals(args: VitalsArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    codes = clinical.VITAL_ORDER if args.vital == "all" else [args.vital]
    idx = 1 if args.which == "previous" else 0
    panels: list[VitalPanel] = []
    parts: list[tuple[str, str]] = []
    notes: list[str] = []
    for code in codes:
        rows = storage.list_observations(_patient_id(), "vital", code, limit=8)
        if idx >= len(rows):
            continue
        row = rows[idx]
        seconds = _seconds_since(row["effective_time"], now)
        stale = idx == 0 and seconds > config.STALE_VITAL_SECONDS
        meta = clinical.VITALS[code]
        panels.append(VitalPanel(
            code=code, label=meta["label"], unit=meta["unit"], shown=_reading(row, now),
            shown_label="Previous" if idx else "Latest", history=[_reading(r, now) for r in rows], stale=stale,
        ))
        parts.append((SPOKEN_LABEL[code], _spoken_with_unit(code, row)))
        if row["flag"]:
            notes.append(f"{SPOKEN_LABEL[code]} is {_flag_words(row['flag'])}")
        if stale:
            notes.append(f"the {SPOKEN_LABEL[code]} reading is over {config.STALE_VITAL_SECONDS // 60} minutes old")

    if not panels:
        what = "an earlier" if idx else "any"
        label = "vital signs" if args.vital == "all" else SPOKEN_LABEL[args.vital]
        return ToolResult(f"There is no {what} {label} reading on file.", ok=False)

    when = "Previous" if idx else "Latest"
    if len(panels) == 1:
        age_text = panels[0].shown.age_text
        speech = f"{when} {parts[0][0]} was {parts[0][1]}, recorded {age_text}."
    else:
        speech = f"{when} vitals: " + ", ".join(f"{a} {b}" for a, b in parts) + f". Recorded {panels[0].shown.age_text}."
    if notes:
        speech += " Note: " + "; ".join(notes) + "."
    return ToolResult(speech, VitalsDisplay(panels=panels))


def show_imaging(args: ImagingArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    modality = None if args.modality == "any" else args.modality
    studies = storage.list_imaging_studies(_patient_id(), modality)
    idx = 1 if args.which == "previous" else 0
    name = MODALITY_NAME.get(modality, "imaging")
    if idx >= len(studies):
        if not studies:
            return ToolResult(f"There is no {name} study on file for this patient.", ok=False)
        return ToolResult(f"There is no earlier {name} study on file.", ok=False)
    study = studies[idx]
    display = _imaging_display(study, study["slice_count"] // 2, now)
    speech = f"Showing the {args.which} {study['description']}, from {display.study.age_text}."
    return ToolResult(speech, display)


def _scroll_3d(args: ScrollArgs, ctx: UiContext) -> ToolResult:
    """Slice scrolling in the 3D viewer: the viewer owns the slice count of the plane being looked at."""
    n, cur = ctx.slice_count or 0, ctx.slice_index or 0
    plane = {"axial": "axial", "coronal": "coronal", "sagittal": "sagittal"}.get(ctx.plane or "", "axial")
    if n < 1:
        return ToolResult("No slices are available in this view.", ok=False)
    if args.direction == "goto":
        if args.slice_number < 1:
            return ToolResult("Which slice number?", ok=False)
        if args.slice_number > n:
            return ToolResult(f"The {plane} view only has {n} slices.", ok=False)
        target = args.slice_number - 1
    else:
        target = {"next": cur + args.count, "previous": cur - args.count, "first": 0, "last": n - 1}[args.direction]
        target = min(max(target, 0), n - 1)
    view = ViewCommand(op="slice", slice_index=target)
    if target == cur:
        edge = "last" if args.direction in ("next", "last") else "first"
        speech = f"Already at the {edge} {plane} slice." if args.direction != "goto" else f"Already on slice {target + 1}."
        return ToolResult(speech, view=view)
    return ToolResult(f"{plane.capitalize()} slice {target + 1} of {n}.", view=view)


def scroll_imaging(args: ScrollArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    if not ctx or not ctx.study_id:
        return ToolResult("No images are on screen. Ask me to show a scan first.", ok=False)
    if ctx.view_mode == "3d":
        return _scroll_3d(args, ctx)
    study = storage.get_imaging_study(ctx.study_id)
    if not study:
        return ToolResult("That study is no longer available.", ok=False)
    n, cur = study["slice_count"], ctx.slice_index or 0
    if args.direction == "goto":
        if args.slice_number < 1:
            return ToolResult("Which slice number?", ok=False)
        if args.slice_number > n:
            return ToolResult(f"This study only has {n} slices.", ok=False)
        target = args.slice_number - 1
    else:
        target = {"next": cur + args.count, "previous": cur - args.count, "first": 0, "last": n - 1}[args.direction]
        target = min(max(target, 0), n - 1)
    if target == cur:
        speech = {"next": "Already at the last slice.", "last": "Already at the last slice.",
                  "previous": "Already at the first slice.", "first": "Already at the first slice.",
                  "goto": f"Already on slice {target + 1}."}[args.direction]
    else:
        speech = f"Slice {target + 1} of {n}."
    return ToolResult(speech, _imaging_display(study, target, now))


ORIENT_PHRASE = {"front": "front", "back": "back", "left": "patient's left side", "right": "patient's right side",
                 "top": "top", "bottom": "bottom"}
PLANE_PHRASE = {"axial": "axial (top-down)", "coronal": "coronal (front-to-back)", "sagittal": "sagittal (side-to-side)"}


def _view_command(args: ViewArgs) -> tuple[Optional[ViewCommand], str]:
    """(command for the viewer, spoken confirmation) or (None, error text)."""
    a = args.action
    if a == "rotate":
        deg = args.degrees or 30
        yaw, pitch = {"left": (-deg, 0), "right": (deg, 0), "up": (0, -deg), "down": (0, deg), "none": (0, 0)}[args.spin]
        if args.spin == "none":
            return None, "Which way should I rotate it? Say left, right, up or down."
        return ViewCommand(op="rotate", yaw=yaw, pitch=pitch), f"Rotating {args.spin} {deg} degrees."
    if a == "zoom":
        if args.zoom == "none":
            return None, "Zoom in or zoom out?"
        factor = 1.4 ** args.steps
        return (ViewCommand(op="zoom", zoom_factor=factor if args.zoom == "in" else 1 / factor),
                f"Zooming {args.zoom}.")
    if a == "reset":
        return ViewCommand(op="reset"), "View reset."
    if a == "plane":
        if args.plane == "none":
            return None, "Which cross-section: axial, coronal or sagittal?"
        return ViewCommand(op="focus", focus=args.plane), f"Showing the {PLANE_PHRASE[args.plane]} cross-section."
    if a == "volume":
        return ViewCommand(op="focus", focus="volume"), "Showing the 3D volume."
    if a == "flat":
        return ViewCommand(op="mode", mode="2d"), "Back to the slice viewer."
    if a == "orient":
        if args.side == "none":
            return None, "From which side: front, back, left, right, top or bottom?"
        return ViewCommand(op="orient", side=args.side), f"Showing the {ORIENT_PHRASE[args.side]} view."
    return ViewCommand(op="cutaway"), "Toggling the cut-away view."


def control_view(args: ViewArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    cmd, speech = _view_command(args)
    if cmd is None:
        return ToolResult(speech, ok=False)
    display: Optional[ImagingDisplay] = None
    if ctx and ctx.study_id and args.action in ("plane", "cutaway"):
        study = storage.get_imaging_study(ctx.study_id)
        if study and _volume_info(study["id"]) is None:
            return ToolResult("This is a single flat image, so it has no cross-sections. I can still rotate and zoom it.", ok=False)
    if not ctx or not ctx.study_id:
        # Nothing on screen yet: open the newest CT so "rotate the scan" just works.
        studies = storage.list_imaging_studies(_patient_id(), "CT") or storage.list_imaging_studies(_patient_id())
        if not studies:
            return ToolResult("There is no imaging study on file to show.", ok=False)
        display = _imaging_display(studies[0], studies[0]["slice_count"] // 2, now)
        speech = f"Opening the {studies[0]['description']} in 3D. " + speech
    if cmd.op != "mode" and (not ctx or ctx.view_mode != "3d"):
        speech = ("Switching to the 3D viewer. " if display is None else "") + speech
    return ToolResult(speech, display, view=cmd)


def get_procedure_info(args: ProcedureArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    proc = storage.get_active_procedure(_patient_id())
    if not proc:
        return ToolResult("No active procedure is recorded.", ok=False)
    start = fmt.parse_iso(proc["start_time"])
    elapsed = fmt.duration((now - start).total_seconds())
    team = (f"Surgeon {proc['surgeon']}, anesthesiologist {proc['anesthesiologist']}, "
            f"scrub nurse {proc['scrub_nurse']}")
    speech = {
        "start_time": f"The operation started at {fmt.clock(start)}, {elapsed} ago.",
        "elapsed": f"The operation has been running for {elapsed}.",
        "name": f"The procedure is {proc['name'][0].lower() + proc['name'][1:]}.",
        "team": team + ".",
        "room": f"This is {proc['room']}.",
        "all": f"{proc['name']}, started at {fmt.clock(start)}, running for {elapsed}.",
    }[args.field]
    rows = [
        InfoRow(label="Procedure", value=proc["name"]),
        InfoRow(label="Started", value=f"{fmt.clock(start)} ({elapsed} ago)"),
        InfoRow(label="Room", value=proc["room"]),
        InfoRow(label="Surgeon", value=proc["surgeon"]),
        InfoRow(label="Anesthesiologist", value=proc["anesthesiologist"]),
        InfoRow(label="Scrub nurse", value=proc["scrub_nurse"]),
    ]
    return ToolResult(speech, InfoDisplay(title="Procedure", rows=rows))


def get_instrument_status(args: InstrumentArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    proc = storage.get_active_procedure(_patient_id())
    rows = storage.list_instruments(proc["id"]) if proc else []
    if not rows:
        return ToolResult("No instrument data is available.", ok=False)

    query = args.instrument.lower().strip()
    generic = {"", "all", "instruments", "instrument", "equipment", "everything"}
    if query not in generic:
        matches = [
            r for r in rows
            if query in r["name"].lower() or any(k.strip() and k.strip() in query for k in r["keywords"].split(","))
        ]
        if not matches:
            return ToolResult(f"I couldn't find an instrument matching {args.instrument}.", ok=False)
        speech = " ".join(f"{r['name']} {STATUS_PHRASE[r['status']]}. {r['detail']}." for r in matches)
        shown = matches
    else:
        flagged = [r for r in rows if r["status"] in ("attention", "fault")]
        speech = f"{len(rows)} instruments tracked. "
        if flagged:
            speech += f"{len(flagged)} {'needs' if len(flagged) == 1 else 'need'} attention: " + "; ".join(
                f"{r['name']}, {r['detail']}" for r in flagged) + "."
        else:
            speech += "All are ready or in use."
        shown = sorted(rows, key=lambda r: {"fault": 0, "attention": 1, "in_use": 2, "ready": 3}[r["status"]])

    display = InstrumentsDisplay(rows=[
        InstrumentRow(name=r["name"], category=r["category"], status=r["status"], detail=r["detail"],
                      uses_remaining=r["uses_remaining"]) for r in shown
    ])
    return ToolResult(speech, display)


def get_labs(args: LabArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    latest = {r["code"]: r for r in storage.latest_lab_per_code(_patient_id())}
    codes = clinical.LAB_ORDER if args.test == "all" else [args.test]
    rows, spoken = [], []
    for code in codes:
        r = latest.get(code)
        if not r:
            continue
        meta = clinical.LABS[code]
        t = fmt.parse_iso(r["effective_time"])
        rows.append(LabRow(
            code=code, label=meta["label"], value_text=clinical.format_value(code, r["value"]), unit=meta["unit"],
            flag=r["flag"], ref_text=clinical.ref_text(code), time_text=fmt.clock(t),
        ))
        spoken.append(r)
    if not rows:
        return ToolResult("No lab results are on file.", ok=False)

    if args.test != "all":
        r, row = spoken[0], rows[0]
        meta = clinical.LABS[args.test]
        flag = f", {_flag_words(r['flag'])}" if r["flag"] else ""
        unit = f" {meta['spoken_unit']}" if meta["spoken_unit"] else ""
        age = fmt.age(_seconds_since(r["effective_time"], now))
        speech = f"{meta['label']} was {clinical.spoken_value(args.test, r['value'])}{unit}{flag}, drawn {age}."
    else:
        abnormal = [f"{x.label} {x.value_text}, {_flag_words(x.flag)}" for x in rows if x.flag]
        speech = ("Pre-op labs. " + ". ".join(abnormal) + ". The rest are in range." if abnormal
                  else "Pre-op labs are all in range.")
    return ToolResult(speech, LabsDisplay(rows=rows))


def get_patient_info(args: PatientInfoArgs, ctx: Optional[UiContext], now: datetime) -> ToolResult:
    p = storage.get_patient(_patient_id())
    if not p:
        return ToolResult("No patient is loaded.", ok=False)
    born = datetime.fromisoformat(p["birth_date"]).date()
    today = now.astimezone(fmt.tz()).date()
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    name = f"{p['given']} {p['family']}"
    allergies = ", ".join(p["allergies"]) or "None known"

    rows_by_field = {
        "allergies": [InfoRow(label="Allergies", value=allergies, emphasis=True)],
        "blood_type": [InfoRow(label="Blood type", value=p["blood_type"] or "Not recorded")],
        "weight": [InfoRow(label="Weight", value=f"{p['weight_kg']:g} kg")],
        "age": [InfoRow(label="Age", value=f"{age} years, {p['sex']}")],
        "medications": [InfoRow(label="Medications", value="; ".join(p["medications"]) or "None")],
        "history": [InfoRow(label="History", value="; ".join(p["history"]) or "None")],
    }
    speech = {
        "allergies": f"Allergies: {allergies}." if p["allergies"] else "No known allergies on file.",
        "blood_type": f"Blood type is {p['blood_type']}." if p["blood_type"] else "Blood type is not recorded.",
        "weight": f"Weight is {p['weight_kg']:g} kilograms.",
        "age": f"{name} is {age} years old, {p['sex']}.",
        "medications": ("Medications: " + "; ".join(p["medications"]) + ".") if p["medications"] else "No medications on file.",
        "history": ("History: " + "; ".join(p["history"]) + ".") if p["history"] else "No history on file.",
    }
    if args.field == "summary":
        rows = [InfoRow(label="Name", value=name), InfoRow(label="MRN", value=p["mrn"]),
                InfoRow(label="Age", value=f"{age} years, {p['sex']}")]
        for key in ("blood_type", "weight", "allergies", "medications", "history"):
            rows += rows_by_field[key]
        sp = f"{name}, {age}-year-old {p['sex']}, blood type {p['blood_type']}. " + speech["allergies"]
        return ToolResult(sp, InfoDisplay(title="Patient", rows=rows))
    return ToolResult(speech[args.field], InfoDisplay(title="Patient", rows=rows_by_field[args.field]))


# --- registry ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    run: Callable[[BaseModel, Optional[UiContext], datetime], ToolResult]


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("get_vitals", "Read the patient's vital signs: blood pressure, heart rate, SpO2, temperature. Use for 'what was the last blood pressure', 'previous heart rate', 'vitals'.", VitalsArgs, get_vitals),
    Tool("show_imaging", "Display a patient's imaging study (CT, X-ray, MRI, ultrasound). Use for 'show the latest CT', 'pull up the chest x-ray'.", ImagingArgs, show_imaging),
    Tool("scroll_imaging", "Move through slices of the image currently on screen. Use for 'next slice', 'go back three', 'last slice', and 'show me slice 7' (direction goto, slice_number 7). Works in the 3D viewer too.", ScrollArgs, scroll_imaging),
    Tool("control_view", "Control the 3D image viewer: rotate the model, zoom in/out, reset, show a cross-section plane (axial, coronal, sagittal), show the 3D volume, look from the front/back/left/right/top/bottom. Use for 'rotate left', 'zoom in', 'show the coronal view', 'turn it 45 degrees', 'show 3D'.", ViewArgs, control_view),
    Tool("get_procedure_info", "Information about the current operation: start time, elapsed time, procedure name, team, room.", ProcedureArgs, get_procedure_info),
    Tool("get_instrument_status", "Status of surgical instruments and equipment: stapler, scissors, camera, insufflator, robotic arms.", InstrumentArgs, get_instrument_status),
    Tool("get_labs", "Laboratory results such as hemoglobin, platelets, INR, creatinine, potassium, glucose.", LabArgs, get_labs),
    Tool("get_patient_info", "Patient facts: allergies, blood type, weight, age, medications, history.", PatientInfoArgs, get_patient_info),
]}


def tool_specs() -> list[dict]:
    """Tool definitions in the format Ollama's /api/chat expects."""
    def clean(schema: dict) -> dict:
        schema = dict(schema)
        schema.pop("title", None)
        schema["properties"] = {
            k: {kk: vv for kk, vv in v.items() if kk != "title"} for k, v in schema.get("properties", {}).items()
        }
        return schema

    return [
        {"type": "function", "function": {
            "name": t.name, "description": t.description, "parameters": clean(t.args_model.model_json_schema())}}
        for t in TOOLS.values()
    ]


INT_FIELDS = {"count", "slice_number", "degrees", "steps"}
# Things small models say instead of the exact enum value, per argument (so 'last' can mean
# "latest" for `which` but stay "last" for a scroll `direction`).
ALIASES: dict[str, dict[str, str]] = {
    "vital": {
        "blood pressure": "bp", "pressure": "bp", "bps": "bp", "heart rate": "hr", "pulse": "hr", "heart": "hr",
        "oxygen": "spo2", "oxygen saturation": "spo2", "sat": "spo2", "sats": "spo2", "saturation": "spo2",
        "o2": "spo2", "temperature": "temp", "vitals": "all", "everything": "all",
    },
    "which": {
        "last": "latest", "most recent": "latest", "current": "latest", "recent": "latest", "newest": "latest",
        "prior": "previous", "earlier": "previous", "older": "previous", "before": "previous",
    },
    "modality": {
        "ct scan": "CT", "cat scan": "CT", "xray": "XR", "x ray": "XR", "radiograph": "XR",
        "ultrasound": "US", "sonogram": "US", "none": "any", "all": "any",
    },
    "direction": {
        "forward": "next", "forwards": "next", "down": "next", "back": "previous", "backward": "previous",
        "prev": "previous", "up": "previous", "go to": "goto", "jump": "goto", "jump to": "goto",
        "specific": "goto", "number": "goto", "beginning": "first", "end": "last",
    },
    "spin": {"anticlockwise": "left", "counterclockwise": "left", "counter clockwise": "left", "clockwise": "right",
             "rotate left": "left", "rotate right": "right", "upward": "up", "upwards": "up", "downward": "down",
             "downwards": "down", "": "none", "null": "none"},
    "zoom": {"zoom in": "in", "closer": "in", "bigger": "in", "magnify": "in", "enlarge": "in", "zoom out": "out",
             "farther": "out", "further": "out", "smaller": "out", "": "none", "null": "none"},
    "plane": {"transverse": "axial", "horizontal": "axial", "frontal": "coronal", "lateral": "sagittal",
              "side": "sagittal", "": "none", "null": "none"},
    "side": {"anterior": "front", "posterior": "back", "rear": "back", "behind": "back", "dorsal": "back",
             "superior": "top", "above": "top", "inferior": "bottom", "below": "bottom", "": "none", "null": "none"},
    "action": {"rotation": "rotate", "turn": "rotate", "spin": "rotate", "zoom in": "zoom", "zoom out": "zoom",
               "reset view": "reset", "default": "reset", "view": "orient", "show plane": "plane",
               "cross section": "plane", "cross_section": "plane", "cut away": "cutaway", "3d": "volume",
               "show volume": "volume", "2d": "flat", "slices": "flat"},
    "field": {
        "start": "start_time", "started": "start_time", "start time": "start_time", "duration": "elapsed",
        "elapsed time": "elapsed", "procedure": "name", "procedure name": "name", "staff": "team",
        "blood type": "blood_type", "blood group": "blood_type", "meds": "medications", "everything": "all",
    },
    "test": {
        "hgb": "hemoglobin", "hb": "hemoglobin", "hct": "hematocrit", "plt": "platelets", "sugar": "glucose",
        "blood sugar": "glucose", "labs": "all", "everything": "all",
    },
}


def normalize_args(raw_args: Optional[dict]) -> dict:
    """Repair common model slips (case, spaces, synonyms, number words) before strict validation."""
    out: dict = {}
    for key, value in (raw_args or {}).items():
        if value is None:
            continue  # models often send null for "not applicable"; let the default apply
        if key in ALIASES and isinstance(value, str):
            v = value.strip().lower().replace("_", " ").replace("-", " ")
            v = ALIASES[key].get(v, v)
            if key == "modality":
                value = v if v == "any" else v.upper()
            else:
                value = v.replace(" ", "_")
        elif key in INT_FIELDS and isinstance(value, str):
            v = value.strip().lower()
            value = int(v) if v.isdigit() else NUMBER_WORDS.get(v, value)
        out[key] = value
    return out


def canonical_name(name: str) -> str:
    """'Get-Vitals ' -> 'get_vitals'. Raises KeyError if it isn't one of our tools."""
    key = name.strip().lower().replace("-", "_").replace(" ", "_")
    if key not in TOOLS:
        raise KeyError(name)
    return key


def validate_call(name: str, raw_args: Optional[dict]) -> BaseModel:
    """Raise KeyError for an unknown tool, pydantic.ValidationError for bad arguments."""
    return TOOLS[canonical_name(name)].args_model(**normalize_args(raw_args))


def execute(name: str, raw_args: Optional[dict], ctx: Optional[UiContext] = None,
            now: Optional[datetime] = None) -> tuple[ToolResult, dict]:
    """Validate arguments, run the tool. Returns (result, cleaned_args)."""
    args = validate_call(name, raw_args)
    return TOOLS[canonical_name(name)].run(args, ctx, now or datetime.now(timezone.utc)), args.model_dump()
