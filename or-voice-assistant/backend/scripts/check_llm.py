"""Does my Ollama model turn spoken commands into the right actions?

    python scripts/check_llm.py                    # uses LLM_MODEL from .env
    python scripts/check_llm.py --model llama3.1:8b

Sends ~20 realistic phrases (including speech-recognition mistakes and phrases the rule-based router
can't handle) straight to the model and reports which tool and arguments it chose, how long it took,
and an accuracy score. Use it to compare models before relying on one.
"""
import argparse
import asyncio
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from models import UiContext  # noqa: E402
from services import assistant_service, llm_service, tools_service  # noqa: E402

IMAGE = UiContext(display_kind="imaging", study_id="study-ct-abdpel", slice_index=3)

# (what the surgeon says, expected tool or None, expected arguments, screen context)
CASES = [
    ("what was the last blood pressure", "get_vitals", {"vital": "bp", "which": "latest"}, None),
    ("and the previous blood pressure", "get_vitals", {"vital": "bp", "which": "previous"}, None),
    ("how fast is his heart beating", "get_vitals", {"vital": "hr"}, None),
    ("how are his sats", "get_vitals", {"vital": "spo2"}, None),
    ("give me all his vitals", "get_vitals", {"vital": "all"}, None),
    ("show the latest see tea", "show_imaging", {"modality": "CT", "which": "latest"}, None),
    ("pull up the chest x-ray", "show_imaging", {"modality": "XR"}, None),
    ("show me the previous CT", "show_imaging", {"modality": "CT", "which": "previous"}, None),
    ("next slice", "scroll_imaging", {"direction": "next"}, IMAGE),
    ("go back three slices", "scroll_imaging", {"direction": "previous", "count": 3}, IMAGE),
    ("show me slice 7", "scroll_imaging", {"direction": "goto", "slice_number": 7}, IMAGE),
    ("jump to the last slice", "scroll_imaging", {"direction": "last"}, IMAGE),
    ("what time did the operation start at", "get_procedure_info", {"field": "start_time"}, None),
    ("how long have we been going", "get_procedure_info", {"field": "elapsed"}, None),
    ("who is the anesthesiologist", "get_procedure_info", {"field": "team"}, None),
    ("is the stapler okay", "get_instrument_status", {"instrument": "stapler"}, None),
    ("what was the last hemoglobin", "get_labs", {"test": "hemoglobin"}, None),
    ("is he allergic to anything", "get_patient_info", {"field": "allergies"}, None),
    ("what is his blood type", "get_patient_info", {"field": "blood_type"}, None),
    ("tell me a joke", None, {}, None),
    ("what's the weather like outside", None, {}, None),
]


def matches(actual: dict, expected: dict) -> bool:
    for key, want in expected.items():
        got = actual.get(key)
        if key == "instrument":  # free text: 'stapler' or 'linear stapler' are both fine
            if str(want).lower() not in str(got).lower():
                return False
        elif got != want:
            return False
    return True


async def main(model: str | None) -> int:
    if model:
        config.LLM_MODEL = model
    config.LLM_TIMEOUT_S = 60  # first call may load the model into memory

    print(f"Ollama: {config.LLM_URL}   model: {config.LLM_MODEL}   strategy: {config.LLM_STRATEGY}\n")
    try:
        installed = await llm_service.list_models()
    except Exception as exc:  # noqa: BLE001
        print(f"Cannot reach Ollama ({exc}).\n  Install it from https://ollama.com and make sure it is running.")
        return 2
    if not any(m == config.LLM_MODEL or m.split(":")[0] == config.LLM_MODEL for m in installed):
        print(f"Model not installed. Run:  ollama pull {config.LLM_MODEL}\nInstalled: {', '.join(installed) or 'none'}")
        return 2

    print("Loading model into memory ...")
    await llm_service.warm_up()
    print()

    passed, times = 0, []
    for phrase, want_tool, want_args, ctx in CASES:
        t0 = time.perf_counter()
        try:
            choice = await llm_service.choose_tool(
                assistant_service._system_prompt(ctx), phrase, tools_service.tool_specs()
            )
            if choice is None:
                got_tool, got_args, err = None, {}, None
            else:
                got_tool = tools_service.canonical_name(choice[0])
                got_args = tools_service.validate_call(got_tool, choice[1]).model_dump()
                err = None
        except Exception as exc:  # noqa: BLE001
            got_tool, got_args, err = "?", {}, f"{type(exc).__name__}: {str(exc)[:80]}"
        ms = int((time.perf_counter() - t0) * 1000)
        times.append(ms)

        ok = err is None and got_tool == want_tool and matches(got_args, want_args)
        passed += ok
        shown = err or (f"{got_tool} {got_args}" if got_tool else "no tool")
        print(f"{'PASS' if ok else 'FAIL'}  {ms:5d} ms  {phrase!r}\n          -> {shown}")
        if not ok and not err:
            print(f"          expected {want_tool} {want_args}")

    pct = 100 * passed // len(CASES)
    print(f"\n{passed}/{len(CASES)} correct ({pct}%). Median {int(statistics.median(times))} ms, slowest {max(times)} ms "
          f"(limit before rules take over: {os_limit()} s).")
    if pct < 90:
        print("Below 90%: try a larger model (e.g. llama3.1:8b, gpt-oss:20b) or LLM_STRATEGY=json.")
    return 0


def os_limit() -> str:
    import os
    return os.getenv("LLM_TIMEOUT_S", "8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", help="override LLM_MODEL for this run")
    sys.exit(asyncio.run(main(parser.parse_args().model)))
