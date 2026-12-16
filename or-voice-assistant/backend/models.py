"""Pydantic schemas shared by routers and services."""
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field

# --- display payloads (what the screen shows) -------------------------------------


class VitalReading(BaseModel):
    value_text: str
    time_text: str
    age_text: str
    flag: Optional[str] = None


class VitalPanel(BaseModel):
    code: str
    label: str
    unit: str
    shown: VitalReading
    shown_label: Literal["Latest", "Previous"]
    history: list[VitalReading]  # newest first, includes the shown reading
    stale: bool = False


class VitalsDisplay(BaseModel):
    kind: Literal["vitals"] = "vitals"
    panels: list[VitalPanel]


class StudyInfo(BaseModel):
    id: str
    modality: str
    description: str
    time_text: str
    age_text: str
    impression: Optional[str] = None


class VolumeInfo(BaseModel):
    """A 3D voxel grid (8-bit, x-fastest then y then z) the browser can fetch and render."""
    url: str
    width: int  # x: patient right -> left
    height: int  # y: anterior -> posterior
    depth: int  # z: head -> feet


class ImagingDisplay(BaseModel):
    kind: Literal["imaging"] = "imaging"
    study: StudyInfo
    slice_index: int
    slice_count: int
    image_urls: list[str]
    volume: Optional[VolumeInfo] = None  # present for CT; None for single projections like X-ray


class LabRow(BaseModel):
    code: str
    label: str
    value_text: str
    unit: str
    flag: Optional[str] = None
    ref_text: str
    time_text: str


class LabsDisplay(BaseModel):
    kind: Literal["labs"] = "labs"
    rows: list[LabRow]


class InstrumentRow(BaseModel):
    name: str
    category: str
    status: Literal["ready", "in_use", "attention", "fault"]
    detail: str
    uses_remaining: Optional[int] = None


class InstrumentsDisplay(BaseModel):
    kind: Literal["instruments"] = "instruments"
    rows: list[InstrumentRow]


class InfoRow(BaseModel):
    label: str
    value: str
    emphasis: bool = False  # e.g. allergies


class InfoDisplay(BaseModel):
    kind: Literal["info"] = "info"
    title: str
    rows: list[InfoRow]


Display = Annotated[
    Union[VitalsDisplay, ImagingDisplay, LabsDisplay, InstrumentsDisplay, InfoDisplay],
    Field(discriminator="kind"),
]

# --- requests / responses ---------------------------------------------------------


Language = Literal["en", "fr", "ar"]


class UiContext(BaseModel):
    """What the screen currently shows, so commands like 'next slice' have something to act on."""
    display_kind: Optional[str] = None
    study_id: Optional[str] = None
    slice_index: Optional[int] = None
    # 3D viewer state (only when view_mode == "3d")
    view_mode: Optional[Literal["2d", "3d"]] = None
    plane: Optional[Literal["volume", "axial", "coronal", "sagittal"]] = None
    slice_count: Optional[int] = None  # slices in the focused plane (3D mode)


class ViewCommand(BaseModel):
    """An instruction for the image viewer. The viewer owns the camera, so these are mostly relative."""
    op: Literal["rotate", "orient", "zoom", "reset", "focus", "slice", "mode", "cutaway"]
    yaw: float = 0.0  # rotate: degrees, + turns the model to the right
    pitch: float = 0.0  # rotate: degrees, + tips the top toward the viewer
    side: Optional[Literal["front", "back", "left", "right", "top", "bottom"]] = None  # orient
    zoom_factor: float = 1.0  # zoom: multiply the current zoom
    focus: Optional[Literal["volume", "axial", "coronal", "sagittal"]] = None
    slice_index: Optional[int] = None  # slice: absolute, 0-based, in the focused plane
    mode: Optional[Literal["2d", "3d"]] = None


class CommandRequest(BaseModel):
    text: str
    context: Optional[UiContext] = None
    language: Language = "en"  # language the surgeon spoke / typed in


class CommandResponse(BaseModel):
    transcript: str
    ok: bool
    tool: Optional[str] = None
    args: dict = Field(default_factory=dict)
    source: Literal["llm", "rules", "none"] = "none"
    speech: str
    display: Optional[Display] = None
    latency_ms: int = 0
    llm_ms: Optional[int] = None
    notice: Optional[str] = None  # e.g. "LLM unavailable, used rule-based routing"
    view: Optional[ViewCommand] = None  # instruction for the 3D / 2D image viewer
    language: Language = "en"  # language of `transcript`
    translated: Optional[str] = None  # English text the LLM saw, when language != en
    translation_engine: Optional[str] = None
    translation_ms: Optional[int] = None


class TranscribeResponse(BaseModel):
    text: str
    latency_ms: int


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=600)


class PatientBanner(BaseModel):
    id: str
    name: str
    mrn: str
    age: int
    sex: str
    blood_type: Optional[str] = None
    allergies: list[str]


class ProcedureInfo(BaseModel):
    id: str
    name: str
    surgeon: str
    anesthesiologist: str
    scrub_nurse: str
    room: str
    start_time: str  # ISO UTC
    status: str


class CaseInfo(BaseModel):
    patient: PatientBanner
    procedure: ProcedureInfo
    server_time: str  # ISO UTC, lets the UI correct for clock drift


class ComponentStatus(BaseModel):
    available: bool
    engine: str
    detail: Optional[str] = None


class StatusResponse(BaseModel):
    llm: ComponentStatus
    stt: ComponentStatus
    stt_languages: dict[str, ComponentStatus] = Field(default_factory=dict)
    translation: Optional[ComponentStatus] = None
    tts: ComponentStatus
    intent_mode: str
