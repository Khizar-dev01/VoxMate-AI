# VoxMate AI - one-click setup + launch helper for Windows PowerShell.
# Usage:  powershell -ExecutionPolicy Bypass -File setup_and_run.ps1

$ErrorActionPreference = "Stop"
Write-Host "=== VoxMate AI setup ===" -ForegroundColor Cyan

# 1. virtual environment
if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv)..."
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "python -m venv failed - is Python 3.10+ on PATH?" }
}

# 2. activation + dependency install
Write-Host "Activating virtual environment..."
& ".\.venv\Scripts\Activate.ps1"
python -m pip install --upgrade pip
pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed (see README section 10 for PyAudio help)." }

# 3. launch
Write-Host "Launching VoxMate AI..." -ForegroundColor Green
python app.py
