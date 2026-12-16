"""Offline speech-to-text using Vosk (Kaldi). Free, runs on CPU, no audio leaves the machine.

Input contract: a mono, 16-bit PCM WAV (the frontend records and encodes it at 16 kHz).
One Vosk model per language (en / fr / ar); each is loaded on first use and cached.
"""
import io
import json
import threading
import wave
from pathlib import Path
from typing import Optional

import config


class SttUnavailable(Exception):
    """Vosk or its model is not installed."""


class SttError(Exception):
    """The audio could not be decoded."""


_models: dict[str, object] = {}
_lock = threading.Lock()


def model_path(lang: str) -> Path:
    try:
        return config.VOSK_MODEL_PATHS[lang]
    except KeyError:
        raise SttError(f"Unsupported language: {lang}") from None


def _load_model(lang: str):
    with _lock:
        if lang in _models:
            return _models[lang]
        try:
            import vosk
        except ImportError as exc:
            raise SttUnavailable("The 'vosk' package is not installed (pip install vosk).") from exc
        path = model_path(lang)
        if not path.exists():
            raise SttUnavailable(
                f"Vosk {lang} model not found at {path}. Run: python scripts/download_vosk_model.py {lang}"
            )
        vosk.SetLogLevel(-1)
        _models[lang] = vosk.Model(str(path))
        return _models[lang]


def status(lang: str = "en") -> tuple[bool, Optional[str]]:
    """(available, reason_if_not). Does not load the model."""
    try:
        import vosk  # noqa: F401
    except ImportError:
        return False, "vosk package not installed"
    if not model_path(lang).exists():
        return False, f"model missing - run scripts/download_vosk_model.py {lang}"
    return True, None


def transcribe_wav(data: bytes, lang: str = "en") -> str:
    try:
        wf = wave.open(io.BytesIO(data), "rb")
    except (wave.Error, EOFError) as exc:
        raise SttError(f"Not a valid WAV file: {exc}") from exc
    with wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getcomptype() != "NONE":
            raise SttError("Audio must be mono 16-bit PCM WAV.")
        model = _load_model(lang)
        from vosk import KaldiRecognizer

        rec = KaldiRecognizer(model, wf.getframerate())
        while True:
            chunk = wf.readframes(4000)
            if not chunk:
                break
            rec.AcceptWaveform(chunk)
        return json.loads(rec.FinalResult()).get("text", "").strip()
