"""Voice pipeline endpoints: audio -> text, text -> answer, text -> audio."""
import time

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

import config
from models import CommandRequest, CommandResponse, SpeakRequest, TranscribeResponse
from services import assistant_service, stt_service, tts_service

router = APIRouter(prefix="/voice", tags=["voice"])

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # ~2.5 min of 16 kHz mono; commands are seconds long


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe(request: Request, lang: str = "en"):
    """Body: raw mono 16-bit PCM WAV (Content-Type: audio/wav). `lang` picks the Vosk model: en, fr or ar."""
    if lang not in config.VOSK_MODEL_PATHS:
        raise HTTPException(status_code=400, detail=f"Unsupported language: {lang}")
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="Empty audio body")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio too long for a voice command")
    started = time.perf_counter()
    try:
        text = await run_in_threadpool(stt_service.transcribe_wav, data, lang)
    except stt_service.SttError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except stt_service.SttUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return TranscribeResponse(text=text, latency_ms=int((time.perf_counter() - started) * 1000))


@router.post("/command", response_model=CommandResponse)
async def command(req: CommandRequest):
    """Text command in (typed, or transcribed speech); spoken sentence + display payload out."""
    return await assistant_service.handle_command(req.text, req.context, language=req.language)


@router.post("/speak")
async def speak(req: SpeakRequest):
    """Synthesise speech locally and return the audio."""
    try:
        audio, media_type = await run_in_threadpool(tts_service.synthesize, req.text)
    except tts_service.TtsUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return Response(content=audio, media_type=media_type)
