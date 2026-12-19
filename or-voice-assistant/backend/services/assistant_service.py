"""Orchestrates one voice command: transcript -> tool choice -> tool run -> spoken + visual answer.

The language model decides what to do. In INTENT_MODE=llm the rule-based router only steps in if the
model is unreachable, too slow, or returns something invalid; in llm_only there is no fallback at all.
"""
import asyncio
import logging
import time
from datetime import datetime
from typing import Optional

from pydantic import ValidationError

import config
from models import CommandResponse, UiContext
from services import intent_service, llm_service, tools_service, translation_service

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the command router for a voice assistant used by a surgical team in an operating room.
Read the spoken request and choose exactly ONE tool with the right arguments. You decide what the system does.

Rules:
- Always pick a tool when the request relates to one. Never answer clinical questions yourself; the tool supplies every number.
- The text comes from speech recognition and may contain mistakes ('see tea' means CT, 'sats' means oxygen). Infer the intent.
- 'last', 'latest', 'current', 'most recent' mean which=latest. 'previous', 'prior', 'one before' mean which=previous.
- Slice numbers are 1-based. 'slice seven' means direction=goto, slice_number=7.
- The 3D image viewer is controlled with control_view: rotate (spin left/right/up/down, degrees), zoom (in/out, steps), reset,
  plane (axial/coronal/sagittal cross-section), volume (3D model), flat (plain 2D slices), orient (front/back/left/right/top/bottom).
- 'Next slice' and 'slice 12' always use scroll_imaging, also while the 3D viewer is open.
- The request may have been translated from French or Arabic, so wording can be unusual. Judge the meaning.
- If nothing fits (jokes, chit-chat, unsupported requests), pick no tool.

Examples (request -> tool and arguments):
what was the last blood pressure -> get_vitals {"vital":"bp","which":"latest"}
the one before that -> get_vitals {"vital":"bp","which":"previous"}
how is his oxygen -> get_vitals {"vital":"spo2","which":"latest"}
show me the latest ct -> show_imaging {"modality":"CT","which":"latest"}
pull up the chest x-ray -> show_imaging {"modality":"XR","which":"latest"}
go to slice number seven -> scroll_imaging {"direction":"goto","slice_number":7}
back three slices -> scroll_imaging {"direction":"previous","count":3}
what time did we start -> get_procedure_info {"field":"start_time"}
how long have we been operating -> get_procedure_info {"field":"elapsed"}
rotate it left forty five degrees -> control_view {"action":"rotate","spin":"left","degrees":45}
turn it upward -> control_view {"action":"rotate","spin":"up"}
zoom in -> control_view {"action":"zoom","zoom":"in"}
zoom out a lot -> control_view {"action":"zoom","zoom":"out","steps":3}
show the coronal view -> control_view {"action":"plane","plane":"coronal"}
show me the axial cross section -> control_view {"action":"plane","plane":"axial"}
show it in 3d -> control_view {"action":"volume"}
view from the left side -> control_view {"action":"orient","side":"left"}
reset the view -> control_view {"action":"reset"}
is the stapler okay -> get_instrument_status {"instrument":"stapler"}
what was the hemoglobin -> get_labs {"test":"hemoglobin"}
is he allergic to anything -> get_patient_info {"field":"allergies"}"""

UNKNOWN = ("Sorry, I didn't understand that. You can ask about vitals, imaging, labs, "
           "instruments, patient details, or the procedure.")
LLM_ONLY_FAILED = "The language model couldn't process that, and rule-based backup is turned off."


def _system_prompt(ctx: Optional[UiContext]) -> str:
    if ctx and ctx.study_id and ctx.view_mode == "3d":
        return SYSTEM_PROMPT + (
            f"\n\nThe 3D viewer is open, showing the {ctx.plane or 'volume'} view at slice {(ctx.slice_index or 0) + 1}"
            f" of {ctx.slice_count or '?'}. Slice requests move through that view; rotation, zoom and planes use control_view."
        )
    if ctx and ctx.study_id:
        return SYSTEM_PROMPT + (
            f"\n\nAn imaging study is on screen, currently at slice {(ctx.slice_index or 0) + 1}. "
            "'next'/'previous' with slice or image means scroll_imaging; a slice number means direction=goto."
        )
    return SYSTEM_PROMPT


async def _ask_llm(text: str, ctx: Optional[UiContext]) -> Optional[intent_service.ToolCall]:
    choice = await llm_service.choose_tool(_system_prompt(ctx), text, tools_service.tool_specs())
    if choice is None:
        return None
    name, args = choice
    name = tools_service.canonical_name(name)  # raises KeyError for an invented tool
    tools_service.validate_call(name, args)  # raises ValidationError for bad arguments
    return intent_service.ToolCall(name, args)


async def handle_command(text: str, ctx: Optional[UiContext] = None, now: Optional[datetime] = None,
                         language: str = "en") -> CommandResponse:
    started = time.perf_counter()
    original = text.strip()
    if not original:
        return CommandResponse(transcript="", ok=False, speech="I didn't hear a command.")

    call: Optional[intent_service.ToolCall] = None
    source, notice, llm_ms = "none", None, None

    # French / Arabic are translated to English first; the model and the rules only ever see English.
    lang = translation_service.detect_language(original, language)
    transcript = original
    translated = engine = None
    translation_ms: Optional[int] = None
    if lang != "en":
        tr = await translation_service.translate_to_english(original, lang)
        if tr:
            transcript, translated, engine, translation_ms = tr.text, tr.text, tr.engine, tr.ms
        else:
            notice = "Translation unavailable; used the original wording"

    def respond(**kw) -> CommandResponse:
        return CommandResponse(
            transcript=original, language=lang, translated=translated, translation_engine=engine,
            translation_ms=translation_ms, latency_ms=int((time.perf_counter() - started) * 1000), **kw,
        )

    llm_only = config.INTENT_MODE == "llm_only"

    if config.INTENT_MODE != "rules":
        t0 = time.perf_counter()
        try:
            call = await asyncio.wait_for(_ask_llm(transcript, ctx), timeout=config.LLM_TIMEOUT_S)
            source = "llm" if call else "none"
        except asyncio.TimeoutError:
            notice = f"LLM took longer than {config.LLM_TIMEOUT_S:g}s"
        except llm_service.LLMError as exc:
            logger.warning("LLM unavailable: %s", exc)
            notice = "LLM unavailable"
        except (KeyError, ValidationError, TypeError) as exc:
            logger.warning("LLM returned an invalid tool call: %s", exc)
            notice = "LLM returned an invalid tool call"
        llm_ms = int((time.perf_counter() - t0) * 1000)

    if call is None and not llm_only:
        call = intent_service.route(transcript, ctx)
        if call:
            source = "rules"
            if notice:
                notice += "; used rule-based routing"

    if call is None:
        speech = LLM_ONLY_FAILED if (llm_only and notice) else UNKNOWN
        return respond(ok=False, speech=speech, source="none", notice=notice, llm_ms=llm_ms)

    result, args = tools_service.execute(call.name, call.args, ctx, now)
    return respond(
        ok=result.ok, tool=call.name, args=args, source=source, speech=result.speech,
        display=result.display, view=result.view, notice=notice, llm_ms=llm_ms,
    )
