import io
import wave

from services import stt_service, tts_service


def make_wav(channels=1, width=2, rate=16000, frames=1600) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(b"\x00" * frames * channels * width)
    return buf.getvalue()


def test_command_endpoint_returns_speech_and_display(client):
    r = client.post("/api/voice/command", json={"text": "What was the last blood pressure?"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] and body["tool"] == "get_vitals"
    assert "118 over 74" in body["speech"]
    assert body["display"]["kind"] == "vitals" and body["latency_ms"] >= 0


def test_command_scroll_uses_ui_context(client):
    ctx = {"display_kind": "imaging", "study_id": "study-ct-abdpel", "slice_index": 3}
    body = client.post("/api/voice/command", json={"text": "next slice", "context": ctx}).json()
    assert body["display"]["slice_index"] == 4 and body["speech"] == "Slice 5 of 8."


def test_transcribe_rejects_empty_body(client):
    assert client.post("/api/voice/transcribe", content=b"").status_code == 400


def test_transcribe_rejects_non_wav(client):
    r = client.post("/api/voice/transcribe", content=b"definitely not audio", headers={"content-type": "audio/wav"})
    assert r.status_code == 400


def test_transcribe_rejects_stereo(client):
    assert client.post("/api/voice/transcribe", content=make_wav(channels=2)).status_code == 400


def test_transcribe_reports_missing_model(client, monkeypatch, tmp_path):
    import config
    monkeypatch.setitem(config.VOSK_MODEL_PATHS, "en", tmp_path / "nope")
    monkeypatch.setattr(stt_service, "_models", {})
    r = client.post("/api/voice/transcribe", content=make_wav())
    assert r.status_code == 503 and "download_vosk_model" in r.json()["detail"]


def test_transcribe_success_path(client, monkeypatch):
    monkeypatch.setattr(stt_service, "transcribe_wav", lambda data, lang="en": "show the latest ct")
    assert client.post("/api/voice/transcribe", content=make_wav()).json()["text"] == "show the latest ct"


def test_speak_returns_audio(client, monkeypatch):
    monkeypatch.setattr(tts_service, "synthesize", lambda text: (b"RIFF" + b"\x00" * 100, "audio/wav"))
    r = client.post("/api/voice/speak", json={"text": "hello"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"


def test_speak_503_when_engine_missing(client, monkeypatch):
    def broken(text):
        raise tts_service.TtsUnavailable("no engine")

    monkeypatch.setattr(tts_service, "synthesize", broken)
    assert client.post("/api/voice/speak", json={"text": "hello"}).status_code == 503


def test_speak_validates_text(client):
    assert client.post("/api/voice/speak", json={"text": ""}).status_code == 422


def test_spoken_go_to_slice_end_to_end(client):
    ctx = {"display_kind": "imaging", "study_id": "study-ct-abdpel", "slice_index": 3}
    body = client.post("/api/voice/command", json={"text": "go to slice number seven", "context": ctx}).json()
    assert body["ok"] and body["display"]["slice_index"] == 6 and body["speech"] == "Slice 7 of 8."


def test_transcribe_passes_language_to_the_right_model(client, monkeypatch):
    seen = []
    monkeypatch.setattr(stt_service, "transcribe_wav", lambda data, lang="en": seen.append(lang) or "ok")
    client.post("/api/voice/transcribe?lang=ar", content=make_wav())
    assert seen == ["ar"]


def test_transcribe_rejects_unknown_language(client):
    assert client.post("/api/voice/transcribe?lang=xx", content=make_wav()).status_code == 400


def test_each_language_has_its_own_missing_model_message(client, monkeypatch, tmp_path):
    import config
    monkeypatch.setitem(config.VOSK_MODEL_PATHS, "fr", tmp_path / "nope")
    monkeypatch.setattr(stt_service, "_models", {})
    r = client.post("/api/voice/transcribe?lang=fr", content=make_wav())
    assert r.status_code == 503 and "download_vosk_model.py fr" in r.json()["detail"]
