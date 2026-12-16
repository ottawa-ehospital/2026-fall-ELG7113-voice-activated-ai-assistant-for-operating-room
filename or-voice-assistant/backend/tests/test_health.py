import config
from services import llm_service


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_status_reports_rules_mode(client):
    body = client.get("/api/status").json()
    assert body["intent_mode"] == "rules"
    assert body["llm"]["available"] is False
    assert {"llm", "stt", "tts", "intent_mode", "stt_languages", "translation"} <= set(body)
    assert set(body["stt_languages"]) == {"en", "fr", "ar"}
    assert "glossary" in body["translation"]["engine"]


def test_status_llm_ok_when_model_present(client, monkeypatch):
    async def fake_models():
        return ["qwen2.5:7b"]

    monkeypatch.setattr(config, "INTENT_MODE", "llm")
    monkeypatch.setattr(llm_service, "list_models", fake_models)
    assert client.get("/api/status").json()["llm"]["available"] is True


def test_case_banner(client):
    body = client.get("/api/case").json()
    assert body["patient"]["name"] == "Daniel Whitaker"
    assert "Latex (mild)" in body["patient"]["allergies"]
    assert body["procedure"]["room"] == "OR 4"
