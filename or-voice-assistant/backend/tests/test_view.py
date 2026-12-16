import json

import pytest

import config
from models import UiContext
from services import phantom_service, tools_service as tools


@pytest.fixture(autouse=True)
def _db(client):
    return client


def call(name, args, ctx=None, now=None):
    from tests.conftest import NOW
    return tools.execute(name, args, ctx, now or NOW)


def test_rotate_left_default_30_degrees():
    r, _ = call("control_view", {"action": "rotate", "spin": "left"})
    assert r.view.op == "rotate" and r.view.yaw == -30 and r.view.pitch == 0


def test_rotate_up_with_degrees():
    r, _ = call("control_view", {"action": "rotate", "spin": "up", "degrees": 45})
    assert r.view.pitch == -45 and "45" in r.speech


def test_rotate_without_direction_asks():
    r, _ = call("control_view", {"action": "rotate"})
    assert not r.ok and "left, right, up or down" in r.speech


def test_zoom_in_and_out_are_inverse():
    a, _ = call("control_view", {"action": "zoom", "zoom": "in", "steps": 2})
    b, _ = call("control_view", {"action": "zoom", "zoom": "out", "steps": 2})
    assert a.view.zoom_factor == pytest.approx(1.96) and a.view.zoom_factor * b.view.zoom_factor == pytest.approx(1)


@pytest.mark.parametrize("plane", ["axial", "coronal", "sagittal"])
def test_plane_focus(plane):
    r, _ = call("control_view", {"action": "plane", "plane": plane})
    assert r.view.op == "focus" and r.view.focus == plane


def test_orient_and_reset_and_flat():
    assert call("control_view", {"action": "orient", "side": "top"})[0].view.side == "top"
    assert call("control_view", {"action": "reset"})[0].view.op == "reset"
    assert call("control_view", {"action": "flat"})[0].view.mode == "2d"


def test_control_view_opens_latest_ct_when_nothing_is_on_screen(client):
    r, _ = call("control_view", {"action": "rotate", "spin": "right"})
    assert r.display.kind == "imaging" and r.display.study.modality == "CT" and r.view.yaw == 30
    assert "Opening" in r.speech


def test_small_model_slips_are_repaired():
    r, args = call("control_view", {"action": "Rotate", "spin": "Anticlockwise", "degrees": "45"})
    assert args["spin"] == "left"
    assert args["degrees"] == 45


def test_aliases_for_plane_and_side():
    assert call("control_view", {"action": "cross section", "plane": "transverse"})[0].view.focus == "axial"
    assert call("control_view", {"action": "view", "side": "posterior"})[0].view.side == "back"


# --- slice scrolling inside the 3D viewer ---------------------------------------------------------

CTX3D = dict(display_kind="imaging", study_id="x", view_mode="3d", plane="coronal", slice_index=60, slice_count=128)


def test_scroll_in_3d_returns_absolute_slice_in_focused_plane(client):
    r, _ = call("scroll_imaging", {"direction": "next", "count": 5}, UiContext(**CTX3D))
    assert r.view.op == "slice" and r.view.slice_index == 65 and "Coronal slice 66 of 128" in r.speech


def test_goto_in_3d_uses_the_planes_own_slice_count(client):
    ctx = UiContext(**CTX3D)
    assert call("scroll_imaging", {"direction": "goto", "slice_number": 100}, ctx)[0].view.slice_index == 99
    r, _ = call("scroll_imaging", {"direction": "goto", "slice_number": 200}, ctx)
    assert not r.ok and "128" in r.speech


def test_scroll_clamps_at_ends_in_3d(client):
    r, _ = call("scroll_imaging", {"direction": "last"}, UiContext(**{**CTX3D, "slice_index": 127}))
    assert r.view.slice_index == 127 and "Already" in r.speech


def test_2d_scroll_unchanged(client):
    r, _ = call("scroll_imaging", {"direction": "next"}, UiContext(display_kind="imaging", study_id="study-ct-abdpel", slice_index=1))
    assert r.view is None and r.display.slice_index == 2


# --- volume data --------------------------------------------------------------------------------

def test_phantom_volume_is_written_and_exposed(client, tmp_path):
    import seed
    from tests.conftest import NOW
    seed.seed(now=NOW, images=True)
    study = tools.storage.list_imaging_studies(config.ACTIVE_PATIENT_ID, "CT")[0]
    meta = json.loads((config.IMAGE_DIR / study["id"] / "volume.json").read_text())
    data = (config.IMAGE_DIR / study["id"] / "volume.bin").read_bytes()
    assert len(data) == meta["width"] * meta["height"] * meta["depth"]
    assert max(data) > 200 and min(data) < 20  # bone and air both present
    display, _ = call("show_imaging", {"modality": "CT"})
    assert display.display.volume.depth == meta["depth"]
    assert display.display.volume.url.endswith("volume.bin")


def test_xray_has_no_volume(client):
    import seed
    from tests.conftest import NOW
    seed.seed(now=NOW, images=True)
    r, _ = call("show_imaging", {"modality": "XR"})
    assert r.display.volume is None


@pytest.mark.parametrize("phrase,action", [
    ("rotate left", "rotate"), ("zoom in", "zoom"), ("show the sagittal view", "plane"),
    ("view from the right side", "orient"), ("reset the view", "reset"), ("show it in 3d", "volume"),
])
def test_rules_route_view_phrases(phrase, action):
    from services import intent_service
    c = intent_service.route(phrase)
    assert c.name == "control_view" and c.args["action"] == action


def test_view_command_in_api_response(client):
    r = client.post("/api/voice/command", json={"text": "rotate left forty five degrees"}).json()
    assert r["tool"] == "control_view" and r["view"]["op"] == "rotate" and r["view"]["yaw"] == -45


def test_cutaway_toggle():
    assert call("control_view", {"action": "cutaway"})[0].view.op == "cutaway"


def test_flat_xray_has_no_cross_sections(client):
    import seed
    from tests.conftest import NOW
    seed.seed(now=NOW, images=True)
    r, _ = call("control_view", {"action": "plane", "plane": "coronal"}, UiContext(display_kind="imaging", study_id="study-xr-chest"))
    assert not r.ok and "flat image" in r.speech
    r, _ = call("control_view", {"action": "rotate", "spin": "left"}, UiContext(display_kind="imaging", study_id="study-xr-chest"))
    assert r.ok and r.view.yaw == -30
