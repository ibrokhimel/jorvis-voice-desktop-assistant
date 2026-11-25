# Jorvis launcher: installs dependencies on first run, then starts the island (which starts the backend).
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv is required: https://docs.astral.sh/uv/' }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'Node.js (npm) is required: https://nodejs.org' }
if (-not (Test-Path "$root\.env")) {
    Copy-Item "$root\.env.example" "$root\.env"
    Write-Warning "Created .env from .env.example. Put your GEMINI_API_KEY in $root\.env and run again."
    exit 1
}

Write-Host 'Syncing Python backend...' -ForegroundColor Cyan
Push-Location "$root\backend"; uv sync --quiet; Pop-Location

Push-Location "$root\app"
if (-not (Test-Path 'node_modules')) {
    Write-Host 'Installing app dependencies...' -ForegroundColor Cyan
    npm ci
}
if (-not (Test-Path 'node_modules\electron\dist\electron.exe')) { node node_modules\electron\install.js }
Write-Host 'Building island...' -ForegroundColor Cyan
npx electron-vite build
Write-Host 'Starting Jorvis. Hold Ctrl+Space (or click the island) to talk. Change the key from the tray icon.' -ForegroundColor Green
npx electron-vite preview
Pop-Location
