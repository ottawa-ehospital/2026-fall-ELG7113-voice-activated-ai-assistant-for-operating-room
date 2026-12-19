# Voice-Activated AI Assistant for the Operating Room

**Project name:** Voice-Activated AI Assistant for the Operating Room (OR Voice Assistant)
**Course:** BMG 5109 Robotic Surgery, Fall 2026, University of Ottawa
**Member:** Hazim Alainachi

## How to run the program (short version)

You need Python 3.11 to 3.13, Node.js 18 or newer, and (optional) [Ollama](https://ollama.com) for the language model.
Full details are in [Quick start](#quick-start) below.

```powershell
# Windows, from the project folder: installs everything and downloads the speech model
powershell -ExecutionPolicy Bypass -File .\setup.ps1

# Terminal 1: backend  (http://localhost:8000)
cd backend
.venv\Scripts\activate
python main.py

# Terminal 2: frontend  (http://localhost:5173)
cd frontend
npm run dev
```

Open http://localhost:5173, click the circle (or press Space) and speak, or type a command such as
*"What was the last blood pressure?"*. Without Ollama the app still works using the rule-based router.
Optional, for the language model: `ollama pull qwen2.5:7b`.

To check the numbers reported in the final report (no Ollama needed except for `check_llm.py`):

```bash
cd backend
python scripts/check_rules.py            # known phrases, rule router + latency
python scripts/check_heldout.py          # 40 held-out phrases (add --llm to test the language model)
python scripts/check_asr_noise.py        # simulated speech-recognition errors
python scripts/check_llm.py              # 21 known phrases through the LLM (needs Ollama)
pytest                                   # 151 backend tests;  cd ../frontend && npm test  -> 32 tests
```

---
A hands-free, local-only voice assistant for the operating room. A surgeon says
*"What was the last blood pressure?"* or *"Show the latest CT"*; the system transcribes the
speech, picks the right tool, reads the answer from the patient database, and responds both
**out loud** and **on screen**.

> **Prototype with synthetic data. Not a medical device. Not for clinical use.**
> All patients, vitals, labs, instrument states and images are made up.

Layout follows your `app-skeleton.md`: React + TypeScript (Vite, CSS Modules) frontend and a
layered FastAPI backend (`routers/ -> services/ + storage.py`), all settings in `.env` via `config.py`.

---

## How a command flows

```
 mic ──► [browser: record + detect end of speech, encode 16 kHz WAV]
            │ POST /api/voice/transcribe
            ▼
        Vosk (offline speech-to-text)            ── free replacement for Whisper
            │ "what was the last blood pressure"
            │ POST /api/voice/command  (+ what's on screen, for "next slice")
            ▼
        Ollama LLM picks ONE tool + arguments    ── 8 s time limit
            │   └── down / slow / invalid? ──► rule-based router (always available)
            ▼
        Tool reads SQLite  ──►  { speech sentence, display payload }
            │
            ├──► screen: vitals card / image viewer / labs / instruments / info
            └──► POST /api/voice/speak ─► pyttsx3 (offline) ─► audio plays in browser
```

**Design decisions worth knowing**

1. **The LLM never writes clinical values.** It only chooses a tool and its arguments. The spoken
   sentence and the on-screen numbers are produced by code from database rows, so the model
   cannot hallucinate a blood pressure.
2. **Two-layer intent routing.** The LLM goes first; a rule-based router is the safety net when
   Ollama is down, slow (>`LLM_TIMEOUT_S`), or returns a malformed call. `INTENT_MODE=rules`
   skips the LLM entirely (about 5 ms per command).
3. **Stale-data warnings.** Every vitals answer says how old the reading is, and warns above 10 min.
4. **Everything stays local.** Speech recognition, the LLM, and speech synthesis all run on the
   machine. Synthesis happens on the backend on purpose: browser `speechSynthesis` can silently
   use cloud voices.
5. **The screen is context.** The frontend tells the backend which study/slice is displayed, so
   *"next slice"*, *"go back three"*, *"last slice"* work by voice.

## French and Arabic

Pick **EN / FR / ع** above the microphone. Speech is recognised in that language, translated to English
**on this machine**, and only then handed to the language model, so tool selection always works on English.

```
 mic ─► Vosk (fr or ar model) ─► "أرني آخر ضغط دم" ─► translate to English ─► "show last blood pressure"
                                                                                  │
                                              LLM picks the tool (same prompt, same tools) ◄┘
```

- **Translation engines** (`TRANSLATION_ENGINE=auto`), first one that works wins: `argos` (optional dedicated
  offline translator), `llm` (the same Ollama model, asked to translate), `glossary` (built-in phrase table for
  the assistant's command vocabulary, so French and Arabic commands still run with nothing installed and Ollama off).
  The log shows the original, the English text and which engine produced it.
- Typed Arabic is detected automatically. Typed French relies on the selector (it cannot be told from English reliably).
- Replies stay in **English** (text and speech). Spoken French or Arabic replies would need a translator back and
  local voices for those languages; that is a natural next step.
- Models: `python scripts/download_vosk_model.py fr` (~40 MB) and `... ar` (~320 MB), or `./setup.sh --languages`.
  Optional dedicated translator: `pip install -r requirements-translate.txt && python scripts/install_translation_models.py`.

## 3D viewer and voice control of the image

Show a CT, then press **3D** (or say *"show it in 3D"*). The screen shows the rotatable model plus axial, coronal and
sagittal cross-sections. **Mouse:** drag the model to rotate, scroll to zoom, click a cross-section to focus it, click
inside the focused one to move the crosshair, scroll to step through slices. **Voice** drives the same state:

| Say | Does |
|---|---|
| "rotate left / right / up / down", "rotate left 45 degrees", "turn it around" | Turns the model (default 30°) |
| "zoom in", "zoom out a lot", "zoom in twice" | Zooms (1.4× per step) |
| "show the coronal view", "axial cross-section", "sagittal" | Focuses that cross-section |
| "slice 30", "next slice", "back three", "last slice" | Moves through the focused plane |
| "view from the left side", "top view", "back view" | Looks from that side |
| "cut-away", "reset the view", "show it in 3D", "back to 2D" | Cut-away on/off, default camera, mode |

If nothing is on screen, a view command opens the latest CT first. A chest X-ray is one flat image, so it can be
tilted and zoomed but has no cross-sections. The 3D model is rendered with WebGL2 (no libraries); the
cross-sections are cut from the same voxel grid in the browser. The demo CTs are **synthetic and built from stacked
2D shapes**, so the 3D model looks like extruded anatomy (ribs as straight rods). Real volumes will look real:
put `volume.bin` (8-bit, x fastest, then y, then z) and `volume.json` (`{"width","height","depth"}`) next to the
slices in `data/images/<study_id>/`.

## How the language model decides what to do

The model reads the transcript and answers one question: *which tool, with which arguments?* Code
then runs that tool against the database. The model never writes a clinical value.

- **Modes (`INTENT_MODE`)**: `llm` (model decides; rules rescue it only if it is down, slower than
  `LLM_TIMEOUT_S`, or returns something invalid), `llm_only` (model decides, **no fallback**, handy to
  prove it is the model doing the work), `rules` (no model).
- **Methods (`LLM_STRATEGY`)**: `auto` uses Ollama's native tool calling and, if the model reports it
  has none, switches to schema-constrained JSON, which works with any model.
- **Forgiving of small-model slips**: `"Blood Pressure"`, `"last"`, `"go to"`, `"seven"`, `null`
  arguments and `Get-Vitals` are repaired before validation. Anything still invalid (invented tool,
  impossible value) is rejected, never guessed.
- **Check your model**: `python scripts/check_llm.py` runs 21 realistic phrases (including speech-recognition
  mistakes) through your model and prints accuracy and latency. Run it before trusting a model, and use it
  to compare models.
- **You can see who decided**: each entry in the on-screen log says whether the language model or the rules
  chose the tool, and the header pill shows `LLM offline` / `Rules fallback` when the model isn't in charge.

## Quick start

**One command (installs Python, Node, the speech engine and every package):**

```bash
./setup.sh                  # macOS / Ubuntu / Debian      (add --with-ollama for the language model)
```
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1      # Windows (add -WithOllama for the language model)
```

Java is not needed. Use **Python 3.11 to 3.13** (3.12 recommended); Python 3.14+ may force pip to compile Rust packages and fail. Then start the two servers as printed at the end of setup, or do it by hand:

```bash
# 1. Backend  (terminal 1)
cd backend
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
python scripts/download_vosk_model.py  # one-time, ~40 MB speech model
python main.py                         # http://localhost:8000  (API docs at /docs)

# 2. Frontend (terminal 2)
cd frontend
npm install
cp .env.example .env
npm run dev                            # http://localhost:5173
```

Optional pieces (the app degrades gracefully without each of them; the header shows what's live):

| Piece | How to enable | Without it |
|---|---|---|
| LLM tool selection | Install [Ollama](https://ollama.com), then `ollama pull qwen2.5:7b` | Rule-based routing is used |
| Speech output on Linux | `sudo apt install espeak-ng` (Windows/macOS have built-in voices) | Answers are on screen only |
| Speech input | `python scripts/download_vosk_model.py` | Type commands or click the example chips |

**Use it:** click the circle (or press **Space**) and speak. It stops when you pause. A USB foot
pedal that sends the Space key gives you true hands-free push-to-talk.

Things to say: *"Rotate left"* · *"Zoom in"* · *"Show the coronal view"* · *"What was the last blood pressure?"* · *"Previous blood pressure"* · *"Show the latest CT"* ·
*"Next slice"* · *"Show me slice 7"* · *"Previous CT"* · *"What time did the operation start?"* · *"How long have we been going?"* ·
*"Stapler status"* · *"Any allergies?"* · *"What was the last hemoglobin?"* · *"Vitals"*

## Tests

```bash
cd backend  && pytest        # 151 tests, no Ollama / microphone / network needed
cd frontend && npm test      # 32 tests
cd frontend && npm run lint && npm run build
```

## File tree

```text
or-voice-assistant/
├── backend/
│   ├── data/                    # SQLite DB + synthetic images (generated, git-ignored)
│   ├── routers/                 # HTTP layer
│   │   ├── case.py              # GET  /api/case          header banner (patient + procedure)
│   │   ├── fhir.py              # GET  /api/fhir/...      Patient, Observation, ImagingStudy, Procedure
│   │   ├── health.py            # GET  /api/health, /api/status   LLM / STT / TTS availability
│   │   └── voice.py             # POST /api/voice/transcribe | command | speak
│   ├── services/                # Business logic + integrations
│   │   ├── assistant_service.py # Orchestrator: LLM first, rules as fallback, then run the tool
│   │   ├── tools_service.py     # The 8 tools -> (spoken sentence + display payload + view command)
│   │   ├── translation_service.py # French/Arabic -> English (argos / LLM / glossary)
│   │   ├── intent_service.py    # Rule-based router + speech-recognition spelling repair
│   │   ├── llm_service.py       # Ollama client with native tool calling
│   │   ├── stt_service.py       # Vosk speech-to-text (one model per language)
│   │   ├── tts_service.py       # pyttsx3 text-to-speech (swap point for Piper)
│   │   ├── fhir_service.py      # DB rows -> FHIR R4-shaped JSON
│   │   ├── phantom_service.py   # Draws synthetic CT / X-ray images and the 3D volume
│   │   ├── simulator_service.py # Appends live-looking monitor readings
│   │   └── formatting.py        # "8:14 AM", "1 hour 47 minutes", "3 days ago"
│   ├── scripts/                 # download_vosk_model.py, check_llm.py, check_rules.py,
│   │                            #   check_heldout.py, check_asr_noise.py, install_translation_models.py
│   ├── tests/                   # 151 tests
│   ├── clinical.py              # Vital/lab catalog: units, LOINC codes, reference ranges
│   ├── config.py                # The only module that reads env vars
│   ├── db.py                    # SQLite schema + connections
│   ├── main.py                  # ENTRY POINT: app, CORS, routers, startup tasks
│   ├── models.py                # Pydantic schemas (requests, responses, display payloads)
│   ├── seed.py                  # Mock hospital dataset (also: python seed.py)
│   ├── storage.py               # All SQL lives here
│   └── .env.example, pytest.ini, requirements*.txt
├── frontend/
│   └── src/
│       ├── api/client.ts        # Only place that calls axios
│       ├── components/          # Header, VoiceControl, Stage (+ VitalsView, ImagingViewer,
│       │                        #   LabsView, InstrumentsView, InfoView, Viewer3D), CommandLog
│       ├── hooks/               # useAssistant (the voice loop), useRecorder (mic + silence
│       │                        #   detection), useCase, useSystemStatus, useNow
│       ├── utils/audio.ts       # Downsample to 16 kHz, encode WAV
│       ├── utils/viewer.ts      # 3D view state + how voice commands change it
│       ├── utils/volume.ts      # Cross-sections cut from the voxel grid
│       ├── utils/volumeGl.ts    # WebGL2 ray-marching renderer
│       ├── types/index.ts       # Mirrors backend/models.py
│       ├── styles/global.css    # Design tokens
│       ├── App.tsx, main.tsx
│       └── *.test.ts(x)
├── .gitignore
└── README.md
```

## Configuration (`backend/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `INTENT_MODE` | `llm` | `llm` = model picks the tool, rules are the fallback. `rules` = no LLM |
| `LLM_MODEL` | `qwen2.5:7b` | Any Ollama model with tool calling (e.g. `llama3.1:8b`, `gpt-oss:20b`) |
| `LLM_TIMEOUT_S` | `8` | Fall back to rules if the model takes longer |
| `VOSK_MODEL_PATH` | `vosk_models/vosk-model-small-en-us-0.15` | Larger Vosk models are more accurate |
| `VOSK_MODEL_PATH_FR` / `_AR` | `vosk-model-small-fr-0.22` / `vosk-model-ar-mgb2-0.4` | French and Arabic speech models |
| `TRANSLATION_ENGINE` | `auto` | `auto` (argos, then LLM, then glossary), or force `argos` / `llm` / `glossary` |
| `RESET_DEMO_ON_START` | `true` | Re-seed on every start so the case always looks ~1h47m in |
| `SIMULATE_LIVE_VITALS` | `true` | New monitor reading every `SIMULATION_INTERVAL_S` seconds |
| `TIMEZONE` | `America/Toronto` | How clock times are spoken |

## Extending it

**Add a tool** (e.g. "ventilator settings"): add an args model + function + `Tool(...)` entry in
`services/tools_service.py`; add a phrase pattern to `services/intent_service.py` for the fallback;
add a test. The LLM picks it up automatically because tool definitions are generated from the args model.

| Need | Where |
|---|---|
| Real hospital data | Replace the bodies of `storage.py` with FHIR REST calls. `fhir_service.py` already shows the mapping |
| Real images | Put slices in `data/images/<study_id>/00.png ...` and add an `imaging_studies` row. Public sets such as MedMNIST or TCIA can feed `seed.py` |
| Better voice | Implement `synthesize()` with Piper in `tts_service.py` |
| New display type | Add a model to `Display` in `models.py`, mirror it in `types/index.ts`, add a component under `Stage.tsx` |

## What is and isn't verified

Verified by running it: all backend and frontend tests, lint, strict TypeScript build; the live API
through the Vite proxy; real text-to-speech (eSpeak -> WAV); image serving; FHIR output shape. The 3D viewer was
driven in a real Chrome (software WebGL2): typed voice-style commands rotated, zoomed, switched cross-sections,
moved slices and toggled the cut-away, and French and Arabic typed commands reached the right tools.

**Not verified during development (no access to these in the build environment), so test them on your own machine first:**
- **French and Arabic speech recognition.** The Vosk fr/ar models could not be downloaded in the build environment, so accuracy is
  unmeasured. The Arabic model is a general broadcast-style model; medical terms and Gulf/Levantine/Maghrebi
  dialects may be recognised poorly. The glossary translator was written from standard vocabulary and has not been
  checked by a native speaker. Run `check_llm.py`-style trials with real speakers before trusting it.
- **LLM translation quality** with your Ollama model, and the optional **Argos** engine (written, not run).
- **Performance on real GPUs and large volumes.** Rendering was checked in software WebGL only. The demo volume is
  128×128×64; real CTs need downsampling before they are sent to the browser.
- **Vosk recognition accuracy.** The model download was blocked in the build environment. The WAV plumbing and
  error handling are tested, but I have not heard it transcribe real speech.
- **A real Ollama model.** The LLM path is tested with the model mocked (valid call, bad call, timeout,
  server down, "no tool"). Check that your chosen model actually calls tools reliably.
- **The browser microphone/VAD.** The audio encoding is unit-tested, but live capture needs a real
  browser. The silence threshold adapts to room noise but is untested in a loud room.

## Known limits / next steps

- **No wake word.** Activation is push-to-talk (Space / foot pedal). Always-listening would need a
  keyword spotter, plus a plan for accidental triggers.
- **Noisy rooms:** Vosk can be restricted to a small command grammar, which improves accuracy
  dramatically but rejects anything outside it. Worth evaluating once you have OR audio.
- **Read-only.** Nothing writes to the chart. Keep it that way until there is auth and audit logging.
- **Clinical deployment** would need authentication, audit trails, and privacy/regulatory review. None of that is here.