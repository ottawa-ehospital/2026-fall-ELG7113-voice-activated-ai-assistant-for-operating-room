import pytest
from pydantic import ValidationError

from models import UiContext
from services import tools_service as tools


def run(name, args, now, ctx=None):
    result, _ = tools.execute(name, args, ctx, now)
    return result


def test_latest_blood_pressure(client, now):
    r = run("get_vitals", {"vital": "bp"}, now)
    assert "118 over 74" in r.speech and "2 minutes ago" in r.speech
    assert r.display.panels[0].shown.value_text == "118/74"


def test_previous_blood_pressure(client, now):
    r = run("get_vitals", {"vital": "bp", "which": "previous"}, now)
    assert "121 over 76" in r.speech
    assert r.display.panels[0].shown_label == "Previous"


def test_all_vitals_include_units(client, now):
    r = run("get_vitals", {}, now)
    assert "72 beats per minute" in r.speech and "98 percent" in r.speech and "36.6 degrees Celsius" in r.speech
    assert len(r.display.panels) == 4


def test_stale_vitals_are_called_out(client, now):
    from datetime import timedelta
    r = run("get_vitals", {"vital": "bp"}, now + timedelta(hours=1))
    assert "minutes old" in r.speech and r.display.panels[0].stale


def test_latest_ct_is_most_recent_study(client, now):
    r = run("show_imaging", {"modality": "CT"}, now)
    assert r.display.study.id == "study-ct-abdpel"
    assert r.display.slice_index == r.display.slice_count // 2
    assert "3 days ago" in r.speech


def test_previous_ct(client, now):
    assert run("show_imaging", {"modality": "CT", "which": "previous"}, now).display.study.id == "study-ct-chest"


def test_missing_modality_is_reported_not_invented(client, now):
    r = run("show_imaging", {"modality": "MRI"}, now)
    assert not r.ok and r.display is None and "MRI" in r.speech


def test_no_earlier_study(client, now):
    assert not run("show_imaging", {"modality": "XR", "which": "previous"}, now).ok


def test_scroll_moves_and_clamps(client, now):
    ctx = UiContext(display_kind="imaging", study_id="study-ct-abdpel", slice_index=4)
    assert run("scroll_imaging", {"direction": "next", "count": 2}, now, ctx).display.slice_index == 6
    assert run("scroll_imaging", {"direction": "previous", "count": 9}, now, ctx).display.slice_index == 0
    assert run("scroll_imaging", {"direction": "last"}, now, ctx).display.slice_index == 7
    at_end = UiContext(study_id="study-ct-abdpel", slice_index=7)
    assert "last slice" in run("scroll_imaging", {"direction": "next"}, now, at_end).speech


def test_goto_slice_is_one_based(client, now):
    ctx = UiContext(study_id="study-ct-abdpel", slice_index=0)
    r = run("scroll_imaging", {"direction": "goto", "slice_number": 7}, now, ctx)
    assert r.display.slice_index == 6 and r.speech == "Slice 7 of 8."
    assert "Already on slice 7" in run("scroll_imaging", {"direction": "goto", "slice_number": 7}, now, UiContext(study_id="study-ct-abdpel", slice_index=6)).speech


def test_goto_out_of_range_is_refused_not_clamped(client, now):
    ctx = UiContext(study_id="study-ct-abdpel", slice_index=2)
    r = run("scroll_imaging", {"direction": "goto", "slice_number": 12}, now, ctx)
    assert not r.ok and r.display is None and "only has 8" in r.speech
    assert not run("scroll_imaging", {"direction": "goto"}, now, ctx).ok


def test_scroll_without_image_on_screen(client, now):
    r = run("scroll_imaging", {"direction": "next"}, now)
    assert not r.ok and "No images" in r.speech


def test_procedure_start_time_and_elapsed(client, now):
    start = run("get_procedure_info", {"field": "start_time"}, now)
    assert "1:13 PM" in start.speech and "1 hour 47 minutes" in start.speech  # seeded 107 min before 15:00 UTC
    assert "1 hour 47 minutes" in run("get_procedure_info", {"field": "elapsed"}, now).speech


def test_instruments_overview_flags_attention(client, now):
    r = run("get_instrument_status", {}, now)
    assert "Linear stapler" in r.speech and r.display.rows[0].status == "attention"


def test_instrument_lookup_by_spoken_alias(client, now):
    r = run("get_instrument_status", {"instrument": "stapler"}, now)
    assert "1 reload remaining" in r.speech and len(r.display.rows) == 1


def test_unknown_instrument(client, now):
    assert not run("get_instrument_status", {"instrument": "teleporter"}, now).ok


def test_single_lab_is_flagged(client, now):
    r = run("get_labs", {"test": "hemoglobin"}, now)
    assert "108 grams per litre" in r.speech and "low" in r.speech


def test_lab_overview(client, now):
    r = run("get_labs", {}, now)
    assert "Hemoglobin 108, low" in r.speech and len(r.display.rows) == 7


def test_patient_allergies(client, now):
    r = run("get_patient_info", {"field": "allergies"}, now)
    assert "Penicillin" in r.speech and "Latex" in r.speech


def test_patient_age_uses_birth_date(client, now):
    assert "58 years old" in run("get_patient_info", {"field": "age"}, now).speech


def test_invalid_arguments_are_rejected():
    with pytest.raises(ValidationError):
        tools.validate_call("get_vitals", {"vital": "lungs"})
    with pytest.raises(KeyError):
        tools.validate_call("launch_missiles", {})


def test_tool_specs_cover_registry():
    specs = tools.tool_specs()
    assert {s["function"]["name"] for s in specs} == set(tools.TOOLS)
    assert all("title" not in s["function"]["parameters"] for s in specs)


def test_model_slips_are_repaired_not_rejected():
    assert tools.validate_call("get_vitals", {"vital": "Blood Pressure", "which": "Last"}).model_dump() == {"vital": "bp", "which": "latest"}
    assert tools.validate_call("show_imaging", {"modality": "ct scan", "which": "prior"}).model_dump() == {"modality": "CT", "which": "previous"}
    assert tools.validate_call("show_imaging", {"modality": "mri"}).modality == "MRI"
    assert tools.validate_call("get_patient_info", {"field": "Blood Type"}).field == "blood_type"
    go = tools.validate_call("scroll_imaging", {"direction": "go to", "slice_number": "seven"})
    assert (go.direction, go.slice_number) == ("goto", 7)
    assert tools.validate_call("scroll_imaging", {"direction": "last"}).direction == "last"  # not hijacked by the 'which' alias
    assert tools.validate_call("get_vitals", {"vital": None, "which": None}).vital == "all"  # null -> default


def test_tool_names_are_canonicalised():
    assert tools.canonical_name(" Get-Vitals ") == "get_vitals"
    with pytest.raises(KeyError):
        tools.canonical_name("delete_patient")
