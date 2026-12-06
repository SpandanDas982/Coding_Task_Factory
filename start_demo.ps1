$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RootDir

$env:PYTHONPATH = Join-Path $RootDir "backend\src"
if (-not $env:CTF_ARTIFACTS_DIR) {
    $env:CTF_ARTIFACTS_DIR = Join-Path $RootDir "samples\runs"
}
$env:CTF_ENABLE_RUN_SUBMISSION = "0"
$env:VITE_DEMO_MODE = "1"

$UvicornExe = Join-Path $RootDir "backend\.venv\Scripts\uvicorn.exe"
$BackendProc = $null

try {
    Write-Host "Starting SWYRITH read-only demo backend on http://127.0.0.1:8000 (CTF_ARTIFACTS_DIR=$env:CTF_ARTIFACTS_DIR)..."
    $BackendProc = Start-Process -FilePath $UvicornExe `
        -ArgumentList "factory.api.app:create_app", "--factory", "--host", "127.0.0.1", "--port", "8000" `
        -NoNewWindow -PassThru

    Write-Host "Starting SWYRITH frontend on http://127.0.0.1:5173..."
    pnpm --dir (Join-Path $RootDir "frontend") dev --host 127.0.0.1 --port 5173
}
finally {
    if ($null -ne $BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
