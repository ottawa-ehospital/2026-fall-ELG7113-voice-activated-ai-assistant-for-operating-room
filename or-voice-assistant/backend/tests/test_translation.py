import asyncio

import pytest

import config
from services import assistant_service, llm_service, translation_service as ts


def run(coro):
    return asyncio.run(coro)


# --- glossary engine (offline, no model) --------------------------------------------------

@pytest.mark.parametrize("text,lang,expected", [
    ("Montre-moi la dernière tension artérielle", "fr", "show last blood pressure"),
    ("Montre-moi la coupe vingt-deux", "fr", "show slice 22"),
    ("Fais pivoter à gauche de quarante-cinq degrés", "fr", "rotate left 45 degrees"),
    ("coupe quatre-vingt", "fr", "slice 80"),
    ("اعرض آخر ضغط دم", "ar", "show last blood pressure"),
    ("اذهب إلى الشريحة ثلاثة وعشرين", "ar", "go to slice 23"),
    ("أدر الصورة إلى اليسار ثلاثين درجة", "ar", "rotate image left 30 degrees"),
    ("كبّر الصورة", "ar", "zoom in image"),
])
def test_glossary_translates_command_vocabulary(text, lang, expected):
    assert ts.glossary_translate(text, lang) == expected


def test_glossary_returns_none_when_nothing_is_recognised():
    assert ts.glossary_translate("blablabla", "fr") is None
    assert ts.glossary_translate("english only", "en") is None


def test_arabic_script_is_detected_whatever_the_selector_says():
    assert ts.detect_language("اعرض الأشعة", "en") == "ar"
    assert ts.detect_language("show ct", "en") == "en"
    assert ts.detect_language("montre le scanner", "fr") == "fr"


# --- engine selection -----------------------------------------------------------------------

def test_llm_engine_is_used_when_available(monkeypatch):
    monkeypatch.setattr(config, "INTENT_MODE", "llm")
    monkeypatch.setattr(config, "TRANSLATION_ENGINE", "auto")
    monkeypatch.setattr(ts, "argos_available", lambda lang: False)

    async def complete(system, user, max_tokens=80):
        assert "French" in system
        return '"What was the last blood pressure?"\nnote'

    monkeypatch.setattr(llm_service, "complete", complete)
    tr = run(ts.translate_to_english("Quelle était la dernière tension ?", "fr"))
    assert tr.engine == "llm" and tr.text == "What was the last blood pressure?"


def test_falls_back_to_glossary_when_llm_is_down(monkeypatch):
    monkeypatch.setattr(config, "INTENT_MODE", "llm")
    monkeypatch.setattr(ts, "argos_available", lambda lang: False)

    async def down(*a, **k):
        raise llm_service.LLMError("down")

    monkeypatch.setattr(llm_service, "complete", down)
    tr = run(ts.translate_to_english("montre moi le dernier scanner", "fr"))
    assert tr.engine == "glossary" and "ct" in tr.text


def test_argos_engine_goes_first_when_installed(monkeypatch):
    monkeypatch.setattr(config, "TRANSLATION_ENGINE", "auto")
    monkeypatch.setattr(ts, "argos_available", lambda lang: True)
    monkeypatch.setattr(ts, "_argos", lambda text, lang: "show the latest CT")
    assert run(ts.translate_to_english("montre le dernier scanner", "fr")).engine == "argos"


def test_english_is_never_translated():
    assert run(ts.translate_to_english("show the ct", "en")) is None


# --- through the assistant ----------------------------------------------------------------------

def test_french_command_reaches_the_tool_via_translation(client):
    r = run(assistant_service.handle_command("Quelle est la dernière tension artérielle", language="fr"))
    assert r.ok and r.tool == "get_vitals" and r.args["vital"] == "bp"
    assert r.language == "fr" and r.translation_engine == "glossary"
    assert r.transcript.startswith("Quelle") and "blood pressure" in r.translated


def test_arabic_command_with_selector_left_on_english(client):
    r = run(assistant_service.handle_command("اعرض آخر ضغط دم"))
    assert r.ok and r.tool == "get_vitals" and r.language == "ar"


def test_llm_sees_only_the_english_translation(client, monkeypatch):
    monkeypatch.setattr(config, "INTENT_MODE", "llm")
    monkeypatch.setattr(ts, "argos_available", lambda lang: True)
    monkeypatch.setattr(ts, "_argos", lambda text, lang: "what is the heart rate")
    seen = []

    async def choose(system, user, tools):
        seen.append(user)
        return ("get_vitals", {"vital": "hr"})

    monkeypatch.setattr(llm_service, "choose_tool", choose)
    r = run(assistant_service.handle_command("Quelle est la fréquence cardiaque ?", language="fr"))
    assert seen == ["what is the heart rate"] and r.source == "llm" and r.args["vital"] == "hr"


def test_untranslatable_text_falls_back_to_original_with_notice(client):
    r = run(assistant_service.handle_command("blablabla", language="fr"))
    assert not r.ok and r.notice and "Translation unavailable" in r.notice


def test_command_endpoint_accepts_language(client):
    r = client.post("/api/voice/command", json={"text": "الضغط الأخير", "language": "ar"}).json()
    assert r["language"] == "ar" and r["translated"]
