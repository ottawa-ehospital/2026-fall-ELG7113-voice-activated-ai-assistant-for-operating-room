from fastapi import APIRouter

import config
from models import ComponentStatus, StatusResponse
from services import llm_service, stt_service, translation_service, tts_service

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/status", response_model=StatusResponse)
async def status():
    """What's working right now: LLM, speech-to-text, text-to-speech."""
    if config.INTENT_MODE == "rules":
        llm = ComponentStatus(available=False, engine="rules", detail="LLM disabled (INTENT_MODE=rules)")
    else:
        try:
            models = await llm_service.list_models()
            has_model = any(m == config.LLM_MODEL or m.split(":")[0] == config.LLM_MODEL for m in models)
            llm = ComponentStatus(
                available=has_model, engine=f"ollama:{config.LLM_MODEL}",
                detail=None if has_model else f"Model not pulled. Run: ollama pull {config.LLM_MODEL}",
            )
        except Exception:  # noqa: BLE001
            llm = ComponentStatus(available=False, engine=f"ollama:{config.LLM_MODEL}", detail="Ollama not reachable")

    stt_ok, stt_reason = stt_service.status()
    tts_ok, tts_reason = tts_service.status()
    stt_languages = {}
    for lang in config.VOSK_MODEL_PATHS:
        ok, why = stt_service.status(lang)
        stt_languages[lang] = ComponentStatus(available=ok, engine=f"vosk:{config.VOSK_MODEL_PATHS[lang].name}", detail=why)
    _, tr_engines = translation_service.status("fr")
    return StatusResponse(
        stt_languages=stt_languages,
        translation=ComponentStatus(available=True, engine=tr_engines),
        llm=llm,
        stt=ComponentStatus(available=stt_ok, engine="vosk", detail=stt_reason),
        tts=ComponentStatus(available=tts_ok, engine="pyttsx3", detail=tts_reason),
        intent_mode=config.INTENT_MODE,
    )
