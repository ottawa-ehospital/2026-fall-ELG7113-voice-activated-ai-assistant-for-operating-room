"""Offline text-to-speech with pyttsx3 (SAPI5 on Windows, NSSpeech on macOS, eSpeak on Linux).

Audio is synthesised on the server and returned to the browser, so spoken patient data never
touches a cloud voice. Swap this module's `synthesize` for Piper if you want more natural voices.
"""
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

import config


class TtsUnavailable(Exception):
    """TTS is disabled or no speech engine is installed."""


_lock = threading.Lock()  # pyttsx3 engines are not thread-safe
_status_cache: tuple[float, bool, Optional[str]] = (0.0, False, None)


def synthesize(text: str) -> tuple[bytes, str]:
    """Return (audio_bytes, media_type)."""
    if not config.TTS_ENABLED:
        raise TtsUnavailable("TTS_ENABLED=false")
    try:
        import pyttsx3
    except ImportError as exc:
        raise TtsUnavailable("pyttsx3 is not installed") from exc

    with _lock, tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "speech.wav"
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", config.TTS_RATE)
            engine.save_to_file(text, str(path))
            engine.runAndWait()
            engine.stop()
        except Exception as exc:  # noqa: BLE001 - engine errors vary by OS
            raise TtsUnavailable(f"Speech engine failed: {exc}") from exc
        data = path.read_bytes() if path.exists() else b""
    if len(data) < 64:
        raise TtsUnavailable("Speech engine produced no audio (is eSpeak / a system voice installed?)")
    media = "audio/wav" if data[:4] == b"RIFF" else "audio/aiff" if data[:4] == b"FORM" else "application/octet-stream"
    return data, media


def status() -> tuple[bool, Optional[str]]:
    """Cached for 60 s because probing the engine is slow."""
    global _status_cache
    checked, ok, reason = _status_cache
    if time.time() - checked < 60:
        return ok, reason
    if not config.TTS_ENABLED:
        result = (False, "disabled (TTS_ENABLED=false)")
    else:
        try:
            import pyttsx3

            with _lock:
                pyttsx3.init().stop()
            result = (True, None)
        except ImportError:
            result = (False, "pyttsx3 not installed")
        except Exception as exc:  # noqa: BLE001
            result = (False, f"no speech engine ({str(exc)[:60]})")
    _status_cache = (time.time(), *result)
    return result
