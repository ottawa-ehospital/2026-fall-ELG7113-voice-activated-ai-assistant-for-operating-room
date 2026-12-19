"""Download and unpack Vosk speech models (one per language).

    python scripts/download_vosk_model.py            # small English model (~40 MB)
    python scripts/download_vosk_model.py fr         # small French model (~40 MB)
    python scripts/download_vosk_model.py ar         # Arabic model (~320 MB, the smallest general Arabic model)
    python scripts/download_vosk_model.py all        # all three
    python scripts/download_vosk_model.py vosk-model-en-us-0.22-lgraph   # any model by full name

Browse models at https://alphacephei.com/vosk/models . If you pick a different model for a language,
set VOSK_MODEL_PATH / VOSK_MODEL_PATH_FR / VOSK_MODEL_PATH_AR in .env.
"""
import sys
import urllib.request
import zipfile
from pathlib import Path

DEFAULTS = {
    "en": "vosk-model-small-en-us-0.15",
    "fr": "vosk-model-small-fr-0.22",
    "ar": "vosk-model-ar-mgb2-0.4",
}
DEST = Path(__file__).resolve().parent.parent / "vosk_models"


def fetch(name: str) -> None:
    DEST.mkdir(exist_ok=True)
    target = DEST / name
    if target.exists():
        print(f"Already installed: {target}")
        return
    url = f"https://alphacephei.com/vosk/models/{name}.zip"
    archive = DEST / f"{name}.zip"
    print(f"Downloading {url} ...")
    urllib.request.urlretrieve(url, archive)
    print("Unpacking ...")
    with zipfile.ZipFile(archive) as z:
        z.extractall(DEST)
    archive.unlink()
    print(f"Installed {target}")


def main() -> None:
    arg = sys.argv[1] if len(sys.argv) > 1 else "en"
    names = list(DEFAULTS.values()) if arg == "all" else [DEFAULTS.get(arg, arg)]
    for name in names:
        fetch(name)


if __name__ == "__main__":
    main()
