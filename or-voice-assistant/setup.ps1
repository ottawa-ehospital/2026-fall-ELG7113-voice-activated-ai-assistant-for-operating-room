# One-shot setup for Windows 10/11 (PowerShell). Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -WithOllama   (also installs Ollama + model, ~4.7 GB)
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Languages    (also French ~40 MB and Arabic ~320 MB speech models)
param([switch]$WithOllama, [switch]$Languages)
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

function Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Has($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

Step "1/5 System packages (Python 3.12, Node.js LTS)"
if (-not (Has winget)) { throw "winget not found. Install 'App Installer' from the Microsoft Store, then re-run." }

# Prefer Python 3.12. Very new Pythons (3.14+) lack prebuilt packages for some dependencies, which makes pip
# try to compile Rust code and fail with "link.exe not found".
function Find-Python {
  foreach ($v in "3.12", "3.13", "3.11") {
    if (Has py) {
      & py "-$v" --version *> $null
      if ($LASTEXITCODE -eq 0) { return @{ Exe = "py"; PyArgs = @("-$v") } }
    }
  }
  if (Has python) {
    $minor = [int](& python -c "import sys; print(sys.version_info.minor)")
    if ($minor -ge 11 -and $minor -le 13) { return @{ Exe = "python"; PyArgs = @() } }
  }
  return $null
}
$PyCmd = Find-Python
if (-not $PyCmd) {
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  Refresh-Path
  $PyCmd = Find-Python
}
if (-not $PyCmd) { throw "Python 3.12 was installed but isn't visible yet. Close and reopen PowerShell, then re-run." }
if (-not (Has node)) {
  winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
  Refresh-Path
}
if (-not (Has node)) { throw "Node was installed but isn't on PATH yet. Close and reopen PowerShell, then re-run." }
$PyExe = $PyCmd.Exe; $PyArgs = $PyCmd.PyArgs
& $PyExe @PyArgs --version
node --version
# Speech output uses the built-in Windows voices; nothing else to install.

Step "2/5 Backend: virtualenv + Python packages"
Set-Location "$Root\backend"
if (Test-Path .venv) {
  # A venv built with an unsupported Python (e.g. 3.14) must be rebuilt.
  $venvMinor = [int](& .\.venv\Scripts\python.exe -c "import sys; print(sys.version_info.minor)" 2>$null)
  if ($venvMinor -lt 11 -or $venvMinor -gt 13) { Remove-Item -Recurse -Force .venv }
}
if (-not (Test-Path .venv)) { & $PyExe @PyArgs -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

Step "3/5 Speech recognition model (Vosk, ~40 MB)"
.\.venv\Scripts\python.exe scripts\download_vosk_model.py en
if ($Languages) {
  .\.venv\Scripts\python.exe scripts\download_vosk_model.py fr
  .\.venv\Scripts\python.exe scripts\download_vosk_model.py ar
} else {
  Write-Host "French and Arabic speech models skipped. Add them later: .\setup.ps1 -Languages"
}

Step "4/5 Frontend: npm packages"
Set-Location "$Root\frontend"
npm install
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

Step "5/5 Local language model (Ollama)"
if ($WithOllama) {
  if (-not (Has ollama)) { winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements; Refresh-Path }
  $model = ((Get-Content "$Root\backend\.env" | Where-Object { $_ -match '^LLM_MODEL=' }) -split '=', 2)[1]
  if (-not $model) { $model = "qwen2.5:7b" }
  ollama pull $model
} else {
  Write-Host "Skipped. The app works without it (rule-based routing). To add it later: .\setup.ps1 -WithOllama"
}

Write-Host @"

Setup complete. Start the app in two PowerShell windows:

  cd backend;  .\.venv\Scripts\Activate.ps1; python main.py
  cd frontend; npm run dev        # then open http://localhost:5173

"@
