"""Rule-based intent router.

Two jobs: (1) the safety net when the LLM is down, slow, or returns something invalid, and
(2) a zero-latency path when INTENT_MODE=rules. It is deliberately conservative: when nothing
matches it returns None and the assistant says it did not understand, rather than guessing.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from models import UiContext


@dataclass
class ToolCall:
    name: str
    args: dict = field(default_factory=dict)


NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "hundred": 100,
}
ORDINALS = {
    "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
    "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12,
}
_NUM = r"(\d+|" + "|".join(NUMBER_WORDS) + r")"
# "slice 7", "slice number seven", "image no 3"
_SLICE_THEN_NUMBER = re.compile(rf"\b(?:slice|slices|image|picture)\s*(?:number|no|num|#)?\s*{_NUM}\b")
# "go to seven", "jump to number 7" (only meaningful when an image is on screen)
_BARE_GOTO = re.compile(rf"^(?:please )?(?:go to|jump to|show me|show|take me to)\s+(?:number\s+)?{_NUM}$")


def _to_int(token: str) -> int:
    return int(token) if token.isdigit() else NUMBER_WORDS[token]


def normalize(text: str) -> str:
    """Lowercase, strip punctuation, and repair common speech-recognition spellings."""
    t = text.lower()
    t = re.sub(r"[^a-z0-9\s/+-]", " ", t)
    t = re.sub(r"\bc\s?t\b", "ct", t)
    t = re.sub(r"\bm\s?r\s?i\b", "mri", t)
    t = re.sub(r"\bx[\s-]?rays?\b", "xray", t)
    t = re.sub(r"\bb\s?p\b", "bp", t)
    t = re.sub(r"\bi\s?n\s?r\b", "inr", t)
    t = re.sub(r"\bs\s?p\s?o\s?(2|two)\b", "spo2", t)
    t = re.sub(r"\bcat scans?\b", "ct", t)
    return re.sub(r"\s+", " ", t).strip()


def _has(pattern: str, t: str) -> bool:
    return re.search(pattern, t) is not None


def _number(t: str) -> int:
    m = re.search(r"\b(\d+)\b", t)
    if m:
        return min(max(int(m.group(1)), 1), 20)
    for word, n in NUMBER_WORDS.items():
        if re.search(rf"\b{word}\b", t):
            return n
    return 1


PREVIOUS = r"\b(previous|prior|older|earlier|before that|one before|before|second to last|last but one)\b"


def _goto(t: str, ctx: Optional[UiContext]) -> Optional[ToolCall]:
    """'show me slice 7', 'go to slice number seven', 'the seventh slice', or 'go to seven' with an image up."""
    m = _SLICE_THEN_NUMBER.search(t)
    if m:
        return ToolCall("scroll_imaging", {"direction": "goto", "slice_number": _to_int(m.group(1))})
    m = re.search(r"\b(" + "|".join(ORDINALS) + r")\s+(?:slice|image|picture)\b", t)
    if m:
        return ToolCall("scroll_imaging", {"direction": "goto", "slice_number": ORDINALS[m.group(1)]})
    if ctx and ctx.study_id:
        m = _BARE_GOTO.match(t)
        if m:
            return ToolCall("scroll_imaging", {"direction": "goto", "slice_number": _to_int(m.group(1))})
    return None


def _scroll(t: str) -> Optional[ToolCall]:
    if not _has(r"\b(slice|slices|image|images|picture|pictures|scroll|page)\b", t):
        return None
    if _has(r"\b(ct|xray|mri|ultrasound|study|scan)\b", t) and not _has(r"\b(slice|slices|scroll)\b", t):
        return None  # "previous scan" means another study, not another slice
    if _has(r"\b(first|beginning|start|top)\b", t):
        return ToolCall("scroll_imaging", {"direction": "first"})
    if _has(r"\b(last|final|end|bottom)\b", t):
        return ToolCall("scroll_imaging", {"direction": "last"})
    if _has(r"\b(previous|prior|back|backward|backwards|up|reverse)\b", t):
        return ToolCall("scroll_imaging", {"direction": "previous", "count": _number(t)})
    if _has(r"\b(next|forward|advance|down|ahead|following)\b", t):
        return ToolCall("scroll_imaging", {"direction": "next", "count": _number(t)})
    return None


# --- 3D viewer: rotate / zoom / planes ----------------------------------------------------------

_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_PLANES = {"axial": "axial", "transverse": "axial", "coronal": "coronal", "frontal": "coronal", "sagittal": "sagittal"}


def _degrees(t: str) -> int:
    """'45 degrees', 'ninety degrees', 'one eighty', 'a hundred and eighty' -> number (0 if none given)."""
    t = re.sub(r"\b(?:one|a) (?:hundred (?:and )?)?eighty\b", "180", t)
    t = re.sub(r"\b(?:two|a) (?:hundred (?:and )?)?seventy\b", "270", t)
    m = re.search(r"\b(\d{1,3})\s*(?:degrees?|deg)\b", t)
    if m:
        return min(int(m.group(1)), 360)
    if not _has(r"\bdegrees?\b", t):
        return 0
    total = 0
    for tok in t.split():
        total += _TENS.get(tok, 0) or (NUMBER_WORDS[tok] if tok in NUMBER_WORDS and tok != "hundred" else 0)
    return min(total, 360)


def _steps(t: str) -> int:
    if _has(r"\b(a lot|much|way|far|fully|max)\b", t):
        return 3
    if _has(r"\b(twice|two times|2 times)\b", t):
        return 2
    if _has(r"\b(three times|3 times)\b", t):
        return 3
    return 1


def _view(t: str, ctx: Optional[UiContext]) -> Optional[ToolCall]:
    def call(**args) -> ToolCall:
        return ToolCall("control_view", args)

    if _has(r"\b(reset|restore|recenter|default)\b", t) and _has(r"\b(view|image|camera|zoom|rotation|scan|ct|3d|model)\b", t):
        return call(action="reset")
    if _has(r"\bcut ?away\b|\bcut away\b", t):
        return call(action="cutaway")
    if _has(r"\b(zoom|magnify|enlarge|closer|bigger|farther|further|smaller)\b", t):
        out = _has(r"\b(out|farther|further|smaller|back)\b", t) and not _has(r"\bzoom in\b", t)
        return call(action="zoom", zoom="out" if out else "in", steps=_steps(t))
    if _has(r"\b(rotate|rotation|turn|spin|swivel|pivot|twist|tilt|flip|orbit)\b", t):
        if _has(r"\b(around|over|upside down)\b", t) and not _has(r"\b(left|right|up|down)\b", t):
            return call(action="rotate", spin="right", degrees=180)
        spin = "none"
        if _has(r"\b(left|anticlockwise|counterclockwise)\b", t):
            spin = "left"
        elif _has(r"\b(right|clockwise)\b", t):
            spin = "right"
        elif _has(r"\b(up|upward|upwards|forward)\b", t):
            spin = "up"
        elif _has(r"\b(down|downward|downwards|backward)\b", t):
            spin = "down"
        return call(action="rotate", spin=spin, degrees=_degrees(t))
    for word, plane in _PLANES.items():
        if _has(rf"\b{word}\b", t) and not _has(r"\d", t):
            return call(action="plane", plane=plane)
    if _has(r"\b(from|view|look|side|show)\b", t):
        side = None
        if _has(r"\b(front|anterior)\b", t):
            side = "front"
        elif _has(r"\b(back|rear|posterior|behind)\b", t) and _has(r"\b(view|from|look)\b", t):
            side = "back"
        elif _has(r"\bleft\b", t) and _has(r"\b(view|side|from)\b", t):
            side = "left"
        elif _has(r"\bright\b", t) and _has(r"\b(view|side|from)\b", t):
            side = "right"
        elif _has(r"\b(top|superior|above)\b", t) and _has(r"\b(view|from|look)\b", t):
            side = "top"
        elif _has(r"\b(bottom|inferior|below)\b", t) and _has(r"\b(view|from|look)\b", t):
            side = "bottom"
        if side:
            return call(action="orient", side=side)
    if _has(r"\b(2d|two d|flat|plain)\b", t) or _has(r"\b(exit|leave|close) (the )?(3d|three d)\b", t):
        return call(action="flat")
    if _has(r"\b(3d|three d|three dimensional|volume|3 d)\b", t):
        return call(action="volume")
    return None


INSTRUMENT_RE = (
    r"\b(vessel sealer|needle driver|electrosurgical|insufflator|insufflation|endoscope|instruments?|"
    r"equipment|stapler|staple|stapling|scissors|forceps|camera|scope|sealer|cautery|bovie|co2|"
    r"arm (?:1|2|3|one|two|three))\b"
)


def _instruments(t: str) -> Optional[ToolCall]:
    m = re.search(INSTRUMENT_RE, t)
    if not m:
        return None
    word = m.group(1)
    return ToolCall("get_instrument_status", {"instrument": "" if word in ("instrument", "instruments", "equipment") else word})


def _patient(t: str) -> Optional[ToolCall]:
    table = [
        (r"\ballerg\w*", "allergies"),
        (r"\b(blood type|blood group)\b", "blood_type"),
        (r"\b(weight|weigh|how heavy|kilos?|kg)\b", "weight"),
        (r"\b(how old|age)\b", "age"),
        (r"\b(medications?|meds|medicine|medicines)\b", "medications"),
        (r"\b(history|comorbidit\w+|conditions)\b", "history"),
        (r"\b(patient summary|patient info|patient information|who is the patient|patient name)\b", "summary"),
    ]
    for pattern, field_ in table:
        if _has(pattern, t):
            return ToolCall("get_patient_info", {"field": field_})
    return None


def _labs(t: str) -> Optional[ToolCall]:
    table = [
        (r"\b(hemoglobin|haemoglobin|hgb|hb)\b", "hemoglobin"),
        (r"\b(hematocrit|haematocrit|hct)\b", "hematocrit"),
        (r"\b(platelets?|plt)\b", "platelets"),
        (r"\binr\b", "inr"),
        (r"\bcreatinine\b", "creatinine"),
        (r"\bpotassium\b", "potassium"),
        (r"\b(glucose|blood sugar|sugar)\b", "glucose"),
    ]
    for pattern, test in table:
        if _has(pattern, t):
            return ToolCall("get_labs", {"test": test})
    if _has(r"\b(labs?|lab results?|bloodwork|blood work|cbc|blood count)\b", t):
        return ToolCall("get_labs", {"test": "all"})
    return None


def _imaging(t: str) -> Optional[ToolCall]:
    if not _has(r"\b(ct|xray|mri|ultrasound|sonogram|radiograph|scans?|imaging|images?|pictures?)\b", t):
        return None
    modality = "any"
    for pattern, m in ((r"\bct\b", "CT"), (r"\b(xray|radiograph)\b", "XR"), (r"\bmri\b", "MRI"), (r"\b(ultrasound|sonogram)\b", "US")):
        if _has(pattern, t):
            modality = m
            break
    return ToolCall("show_imaging", {"modality": modality, "which": "previous" if _has(PREVIOUS, t) else "latest"})


def _procedure(t: str) -> Optional[ToolCall]:
    about_case = _has(r"\b(operation|surgery|procedure|case|we|it)\b", t)
    if _has(r"\b(start|started|begin|began|begun)\b", t) and about_case:
        return ToolCall("get_procedure_info", {"field": "start_time"})
    if _has(r"\b(how long|elapsed|duration|been going|been running|so far|operating time)\b", t):
        return ToolCall("get_procedure_info", {"field": "elapsed"})
    if _has(r"\b(surgeon|team|anesthesiologist|anaesthetist|anesthetist|nurse|staff)\b", t):
        return ToolCall("get_procedure_info", {"field": "team"})
    if _has(r"\broom\b", t):
        return ToolCall("get_procedure_info", {"field": "room"})
    if _has(r"\b(what|which)\b", t) and _has(r"\b(procedure|operation|surgery)\b", t):
        return ToolCall("get_procedure_info", {"field": "name"})
    return None


def _vitals(t: str) -> Optional[ToolCall]:
    table = [
        (r"\b(blood pressure|bp|pressure)\b", "bp"),
        (r"\b(heart rate|pulse|heartbeat|hr|heart)\b", "hr"),
        (r"\b(oxygen|sats?|saturation|saturations|spo2|o2)\b", "spo2"),
        (r"\b(temperature|temp)\b", "temp"),
    ]
    found = [code for pattern, code in table if _has(pattern, t)]
    if not found and _has(r"\b(vitals?|vital signs|numbers)\b", t):
        found = ["all"]
    if not found:
        return None
    vital = found[0] if len(found) == 1 else "all"
    return ToolCall("get_vitals", {"vital": vital, "which": "previous" if _has(PREVIOUS, t) else "latest"})


def route(text: str, ctx: Optional[UiContext] = None) -> Optional[ToolCall]:
    """Return the tool call for a transcript, or None if nothing matches confidently."""
    t = normalize(text)
    if not t:
        return None
    view = _view(t, ctx)
    if view:
        return view
    goto = _goto(t, ctx)
    if goto:
        return goto
    for matcher in (_scroll, _instruments, _patient, _labs, _imaging, _procedure, _vitals):
        call = matcher(t)
        if call:
            return call
    return None
