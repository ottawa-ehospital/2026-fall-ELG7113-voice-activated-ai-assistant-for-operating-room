"""Central configuration. Everything is read from environment variables / .env.

Other modules do `import config` and read `config.X` at call time (not
`from config import X`) so tests can monkeypatch settings.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).parent


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _path(name: str, default: Path) -> Path:
    p = Path(os.getenv(name, str(default)))
    return p if p.is_absolute() else BASE_DIR / p


APP_NAME = os.getenv("APP_NAME", "OR Voice Assistant API")

CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]

TIMEZONE = os.getenv("TIMEZONE", "America/Toronto")

# --- storage ---------------------------------------------------------------
DATA_DIR = _path("DATA_DIR", BASE_DIR / "data")
DB_PATH = _path("DB_PATH", DATA_DIR / "or_assistant.db")
IMAGE_DIR = _path("IMAGE_DIR", DATA_DIR / "images")

# --- demo case -------------------------------------------------------------
ACTIVE_PATIENT_ID = os.getenv("ACTIVE_PATIENT_ID", "pt-001")
RESET_DEMO_ON_START = _bool("RESET_DEMO_ON_START", True)
SIMULATE_LIVE_VITALS = _bool("SIMULATE_LIVE_VITALS", True)
SIMULATION_INTERVAL_S = float(os.getenv("SIMULATION_INTERVAL_S", "30"))
STALE_VITAL_SECONDS = int(os.getenv("STALE_VITAL_SECONDS", "600"))

# --- LLM -------------------------------------------------------------------
LLM_URL = os.getenv("LLM_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
LLM_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "8"))
# "llm"      = the model decides; rules only rescue it when it fails
# "llm_only" = the model decides, no rules fallback (use this to prove the model is doing the work)
# "rules"    = no model at all
INTENT_MODE = os.getenv("INTENT_MODE", "llm").strip().lower()
# How we ask the model: "tools" (native tool calling), "json" (schema-constrained JSON, works with any
# model), or "auto" (tools, switching to json if the model says it doesn't support tools).
LLM_STRATEGY = os.getenv("LLM_STRATEGY", "auto").strip().lower()

# --- speech ----------------------------------------------------------------
VOSK_MODEL_PATH = _path("VOSK_MODEL_PATH", BASE_DIR / "vosk_models" / "vosk-model-small-en-us-0.15")
# One Vosk model per input language (the recogniser must be chosen before audio is decoded).
VOSK_MODEL_PATHS = {
    "en": VOSK_MODEL_PATH,
    "fr": _path("VOSK_MODEL_PATH_FR", BASE_DIR / "vosk_models" / "vosk-model-small-fr-0.22"),
    "ar": _path("VOSK_MODEL_PATH_AR", BASE_DIR / "vosk_models" / "vosk-model-ar-mgb2-0.4"),
}
# --- translation (French / Arabic -> English, before the LLM picks a tool) -----------------
# "auto" tries argos (if installed), then the local LLM, then the built-in command glossary.
# Or force one: "argos", "llm", "glossary".
TRANSLATION_ENGINE = os.getenv("TRANSLATION_ENGINE", "auto").strip().lower()
TRANSLATION_TIMEOUT_S = float(os.getenv("TRANSLATION_TIMEOUT_S", "6"))
TTS_ENABLED = _bool("TTS_ENABLED", True)
TTS_RATE = int(os.getenv("TTS_RATE", "170"))

DATA_DIR.mkdir(parents=True, exist_ok=True)
