#!/usr/bin/env bash
# One-shot setup for macOS and Debian/Ubuntu Linux.
#   ./setup.sh                 install everything needed, set up backend + frontend
#   ./setup.sh --with-ollama   also install Ollama and download the language model (~4.7 GB)
#   ./setup.sh --languages     also download the French (~40 MB) and Arabic (~320 MB) speech models
set -euo pipefail

WITH_OLLAMA=false
WITH_LANGUAGES=false
for arg in "$@"; do
  [[ "$arg" == "--with-ollama" ]] && WITH_OLLAMA=true
  [[ "$arg" == "--languages" ]] && WITH_LANGUAGES=true
done
ROOT="$(cd "$(dirname "$0")" && pwd)"
OS="$(uname -s)"
say() { printf "\n\033[1;36m== %s\033[0m\n" "$*"; }

# Python 3.11-3.13 only: newer versions lack prebuilt wheels for some dependencies.
find_py() {
  for c in python3.12 python3.13 python3.11 python3; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)' 2>/dev/null; then
      echo "$c"; return 0
    fi
  done
  return 1
}
need_py() { find_py >/dev/null; }
need_node() { command -v node >/dev/null && [[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ]]; }

say "1/5 System packages (Python 3.11+, Node 20+, speech engine)"
if [[ "$OS" == "Darwin" ]]; then
  command -v brew >/dev/null || { echo "Install Homebrew first: https://brew.sh"; exit 1; }
  need_py   || brew install python@3.12
  need_node || brew install node@22 && brew link --overwrite node@22 2>/dev/null || true
  # macOS has a built-in speech engine, nothing more to install.
elif command -v apt-get >/dev/null; then
  sudo apt-get update
  sudo apt-get install -y python3 python3-venv python3-pip curl ca-certificates unzip espeak-ng libespeak1
  if ! need_node; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
    sudo apt-get install -y nodejs
  fi
else
  echo "Unsupported system. Install Python 3.11+, Node 20+ and espeak-ng yourself, then re-run."; exit 1
fi
need_py   || { echo "Python 3.11 to 3.13 is required (found: $(python3 --version 2>&1))"; exit 1; }
need_node || { echo "Node 20+ is required"; exit 1; }
PY="$(find_py)"
echo "Python $($PY --version | cut -d' ' -f2), Node $(node --version)"

say "2/5 Backend: virtualenv + Python packages"
cd "$ROOT/backend"
if [[ -d .venv ]] && ! .venv/bin/python -c 'import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)' 2>/dev/null; then
  rm -rf .venv   # built with an unsupported Python
fi
[[ -d .venv ]] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt
[[ -f .env ]] || cp .env.example .env

say "3/5 Speech recognition model (Vosk, ~40 MB)"
.venv/bin/python scripts/download_vosk_model.py en
if $WITH_LANGUAGES; then
  .venv/bin/python scripts/download_vosk_model.py fr
  .venv/bin/python scripts/download_vosk_model.py ar
else
  echo "French and Arabic speech models skipped. Add them later: ./setup.sh --languages"
fi

say "4/5 Frontend: npm packages"
cd "$ROOT/frontend"
npm install
[[ -f .env ]] || cp .env.example .env

say "5/5 Local language model (Ollama)"
if $WITH_OLLAMA; then
  if ! command -v ollama >/dev/null; then
    if [[ "$OS" == "Darwin" ]]; then brew install ollama; else curl -fsSL https://ollama.com/install.sh | sh; fi
  fi
  MODEL="$(grep -E '^LLM_MODEL=' "$ROOT/backend/.env" | cut -d= -f2)"
  ollama pull "${MODEL:-qwen2.5:7b}"
else
  echo "Skipped. The app works without it (rule-based routing). To add it later: ./setup.sh --with-ollama"
fi

cat <<DONE

Setup complete. Start the app in two terminals:

  cd backend  && source .venv/bin/activate && python main.py
  cd frontend && npm run dev          # then open http://localhost:5173

DONE
