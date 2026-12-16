import pytest

from services.intent_service import normalize, route


@pytest.mark.parametrize("phrase, tool, args", [
    ("What was the last blood pressure?", "get_vitals", {"vital": "bp", "which": "latest"}),
    ("previous blood pressure", "get_vitals", {"vital": "bp", "which": "previous"}),
    ("what's the heart rate", "get_vitals", {"vital": "hr"}),
    ("what are his sats", "get_vitals", {"vital": "spo2"}),
    ("give me the vitals", "get_vitals", {"vital": "all"}),
    ("heart rate and oxygen", "get_vitals", {"vital": "all"}),
    ("Show the latest CT", "show_imaging", {"modality": "CT", "which": "latest"}),
    ("show the latest C T", "show_imaging", {"modality": "CT"}),
    ("pull up the chest x-ray", "show_imaging", {"modality": "XR"}),
    ("show me the previous CT scan", "show_imaging", {"modality": "CT", "which": "previous"}),
    ("show the prior MRI", "show_imaging", {"modality": "MRI", "which": "previous"}),
    ("next slice", "scroll_imaging", {"direction": "next", "count": 1}),
    ("go back three slices", "scroll_imaging", {"direction": "previous", "count": 3}),
    ("scroll down five", "scroll_imaging", {"direction": "next", "count": 5}),
    ("last slice", "scroll_imaging", {"direction": "last"}),
    ("show me slice 7", "scroll_imaging", {"direction": "goto", "slice_number": 7}),
    ("go to slice number seven", "scroll_imaging", {"direction": "goto", "slice_number": 7}),
    ("jump to image three", "scroll_imaging", {"direction": "goto", "slice_number": 3}),
    ("go to the seventh slice", "scroll_imaging", {"direction": "goto", "slice_number": 7}),
    ("show me slice number 2 of the ct", "scroll_imaging", {"direction": "goto", "slice_number": 2}),
    ("first image", "scroll_imaging", {"direction": "first"}),
    ("What time did the operation start at?", "get_procedure_info", {"field": "start_time"}),
    ("what time did we start", "get_procedure_info", {"field": "start_time"}),
    ("how long have we been going", "get_procedure_info", {"field": "elapsed"}),
    ("who is the anesthesiologist", "get_procedure_info", {"field": "team"}),
    ("what procedure are we doing", "get_procedure_info", {"field": "name"}),
    ("stapler status", "get_instrument_status", {"instrument": "stapler"}),
    ("what's the insufflation pressure", "get_instrument_status", {"instrument": "insufflation"}),
    ("how are the instruments", "get_instrument_status", {"instrument": ""}),
    ("what was the last hemoglobin", "get_labs", {"test": "hemoglobin"}),
    ("what's his INR", "get_labs", {"test": "inr"}),
    ("any labs back", "get_labs", {"test": "all"}),
    ("does he have any allergies", "get_patient_info", {"field": "allergies"}),
    ("what is his blood type", "get_patient_info", {"field": "blood_type"}),
])
def test_routes(phrase, tool, args):
    call = route(phrase)
    assert call is not None, phrase
    assert call.name == tool
    assert {k: call.args[k] for k in args} == args


@pytest.mark.parametrize("phrase", ["", "tell me a joke", "play some music", "what's the weather"])
def test_unrelated_speech_is_not_guessed(phrase):
    assert route(phrase) is None


def test_blood_pressure_never_means_blood_type():
    assert route("blood pressure").name == "get_vitals"
    assert route("blood type").name == "get_patient_info"


def test_normalize_repairs_recognition_spellings():
    assert normalize("Show the C.T.") == "show the ct"
    assert normalize("what is the B P") == "what is the bp"
    assert normalize("S P O two") == "spo2"
    assert normalize("an X ray") == "an xray"


def test_bare_number_only_means_slice_when_an_image_is_on_screen():
    from models import UiContext
    assert route("go to seven") is None
    call = route("go to seven", UiContext(study_id="study-ct-abdpel", slice_index=0))
    assert call.args == {"direction": "goto", "slice_number": 7}
