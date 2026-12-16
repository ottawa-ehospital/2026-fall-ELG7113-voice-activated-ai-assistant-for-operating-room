import asyncio

import pytest

import config
from services import assistant_service, llm_service


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def llm_mode(client, monkeypatch):
    monkeypatch.setattr(config, "INTENT_MODE", "llm")
    monkeypatch.setattr(config, "LLM_TIMEOUT_S", 0.3)


def fake_choice(result=None, exc=None, delay=0.0):
    async def choose(system, user, tools):
        if delay:
            await asyncio.sleep(delay)
        if exc:
            raise exc
        return result

    return choose


def test_rules_mode_never_calls_llm(client, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("LLM must not be called in rules mode")

    monkeypatch.setattr(llm_service, "choose_tool", boom)
    r = run(assistant_service.handle_command("what was the last blood pressure"))
    assert r.source == "rules" and "118 over 74" in r.speech and r.llm_ms is None


def test_llm_choice_is_used(llm_mode, monkeypatch):
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(("get_vitals", {"vital": "hr"})))
    r = run(assistant_service.handle_command("how fast is his ticker going"))  # rules would not match this
    assert r.source == "llm" and r.tool == "get_vitals" and "72 beats per minute" in r.speech and r.notice is None


def test_llm_down_falls_back_to_rules(llm_mode, monkeypatch):
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(exc=llm_service.LLMError("refused")))
    r = run(assistant_service.handle_command("show the latest CT"))
    assert r.source == "rules" and r.tool == "show_imaging" and "unavailable" in r.notice


def test_llm_timeout_falls_back_to_rules(llm_mode, monkeypatch):
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(("get_vitals", {}), delay=2))
    r = run(assistant_service.handle_command("last blood pressure"))
    assert r.source == "rules" and "longer than" in r.notice


@pytest.mark.parametrize("bad", [("get_vitals", {"vital": "lungs"}), ("delete_patient", {})])
def test_invalid_llm_tool_call_falls_back(llm_mode, monkeypatch, bad):
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(bad))
    r = run(assistant_service.handle_command("last blood pressure"))
    assert r.source == "rules" and r.tool == "get_vitals" and "invalid" in r.notice


def test_llm_declines_then_rules_still_answer(llm_mode, monkeypatch):
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(None))
    r = run(assistant_service.handle_command("last blood pressure"))
    assert r.source == "rules" and r.ok


def test_unknown_command_says_so(client):
    r = run(assistant_service.handle_command("tell me a joke"))
    assert not r.ok and r.tool is None and "didn't understand" in r.speech


def test_empty_command(client):
    r = run(assistant_service.handle_command("   "))
    assert not r.ok and "didn't hear" in r.speech


def test_extract_tool_call_structured_and_text_forms():
    structured = {"message": {"tool_calls": [{"function": {"name": "get_vitals", "arguments": {"vital": "bp"}}}]}}
    assert llm_service.extract_tool_call(structured) == ("get_vitals", {"vital": "bp"})
    as_string = {"message": {"tool_calls": [{"function": {"name": "get_labs", "arguments": '{"test": "inr"}'}}]}}
    assert llm_service.extract_tool_call(as_string) == ("get_labs", {"test": "inr"})
    printed = {"message": {"content": 'Sure: {"name": "show_imaging", "arguments": {"modality": "CT"}}'}}
    assert llm_service.extract_tool_call(printed) == ("show_imaging", {"modality": "CT"})
    assert llm_service.extract_tool_call({"message": {"content": "NONE"}}) is None


def test_sloppy_but_understandable_llm_output_is_accepted(llm_mode, monkeypatch):
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(("Get-Vitals", {"vital": "Blood Pressure", "which": "Previous"})))
    r = run(assistant_service.handle_command("the one before that"))
    assert r.source == "llm" and r.tool == "get_vitals" and r.args == {"vital": "bp", "which": "previous"}
    assert "121 over 76" in r.speech


def test_llm_only_mode_never_uses_rules(client, monkeypatch):
    monkeypatch.setattr(config, "INTENT_MODE", "llm_only")
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(exc=llm_service.LLMError("down")))
    r = run(assistant_service.handle_command("what was the last blood pressure"))  # rules WOULD match this
    assert not r.ok and r.tool is None and r.source == "none" and "turned off" in r.speech and r.notice == "LLM unavailable"


def test_llm_only_mode_uses_the_models_choice(client, monkeypatch):
    monkeypatch.setattr(config, "INTENT_MODE", "llm_only")
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(("scroll_imaging", {"direction": "goto", "slice_number": 7})))
    from models import UiContext
    ctx = UiContext(study_id="study-ct-abdpel", slice_index=0)
    r = run(assistant_service.handle_command("seven please", ctx))
    assert r.source == "llm" and r.display.slice_index == 6


def test_fallback_notice_says_rules_took_over(llm_mode, monkeypatch):
    monkeypatch.setattr(llm_service, "choose_tool", fake_choice(exc=llm_service.LLMError("down")))
    assert run(assistant_service.handle_command("show the latest CT")).notice == "LLM unavailable; used rule-based routing"


# --- the HTTP side of llm_service, with Ollama's replies faked ------------------------------


def fake_ollama(monkeypatch, replies):
    """Make llm_service._post_chat return/raise each item of `replies` in turn, recording payloads."""
    sent = []

    async def post(payload):
        sent.append(payload)
        item = replies[min(len(sent) - 1, len(replies) - 1)]
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(llm_service, "_post_chat", post)
    return sent


def specs():
    from services import tools_service
    return tools_service.tool_specs()


def test_auto_strategy_switches_to_json_when_model_lacks_tools(client, monkeypatch):
    monkeypatch.setattr(llm_service, "_tools_unsupported", False)
    monkeypatch.setattr(config, "LLM_STRATEGY", "auto")
    sent = fake_ollama(monkeypatch, [
        llm_service.LLMError('LLM HTTP 400: {"error":"gemma2 does not support tools"}', status=400),
        {"message": {"content": '{"tool": "get_labs", "args": {"test": "inr"}}'}},
    ])
    assert run(llm_service.choose_tool("sys", "inr please", specs())) == ("get_labs", {"test": "inr"})
    assert "tools" in sent[0] and "format" in sent[1] and "tools" not in sent[1]
    assert "get_labs" in sent[1]["messages"][0]["content"]  # catalog was added to the prompt
    # the next call goes straight to json, no wasted round trip
    run(llm_service.choose_tool("sys", "again", specs()))
    assert "format" in sent[2]


def test_json_strategy_none_means_no_tool(client, monkeypatch):
    monkeypatch.setattr(config, "LLM_STRATEGY", "json")
    fake_ollama(monkeypatch, [{"message": {"content": '{"tool": "none", "args": {}}'}}])
    assert run(llm_service.choose_tool("sys", "tell me a joke", specs())) is None


def test_json_strategy_rejects_garbage(client, monkeypatch):
    monkeypatch.setattr(config, "LLM_STRATEGY", "json")
    fake_ollama(monkeypatch, [{"message": {"content": "I think you want vitals"}}])
    with pytest.raises(llm_service.LLMError):
        run(llm_service.choose_tool("sys", "x", specs()))


def test_other_http_errors_are_not_mistaken_for_missing_tool_support(client, monkeypatch):
    monkeypatch.setattr(llm_service, "_tools_unsupported", False)
    monkeypatch.setattr(config, "LLM_STRATEGY", "auto")
    fake_ollama(monkeypatch, [llm_service.LLMError('LLM HTTP 404: model "qwen" not found', status=404)])
    with pytest.raises(llm_service.LLMError):
        run(llm_service.choose_tool("sys", "x", specs()))
