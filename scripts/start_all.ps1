# Launch JobHunt AI Backend (FastAPI) + Frontend (Vite React) on Windows
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path "$Root\.env")) {
    Copy-Item "$Root\.env.example" "$Root\.env"
    Write-Host "Created .env from .env.example — add your GEMINI_API_KEY and job board keys when ready." -ForegroundColor Yellow
}

$VenvPython = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Virtual environment not found at $Root\.venv. Create it with: uv venv --python 3.12" -ForegroundColor Red
    exit 1
}

Write-Host "Starting JobHunt AI Backend on http://localhost:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; & '$VenvPython' -m uvicorn app.main:app --reload --port 8000"

Write-Host "Starting JobHunt AI Frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev"

Write-Host "Open http://localhost:5173 in your browser." -ForegroundColor Green
