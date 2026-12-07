@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0data\scenario_preview.html" (
    echo [preview] scenario_preview.html not found - generating first...
    if not exist "%~dp0data" mkdir "%~dp0data"
    docker build -q -t riverguard-tools . >nul || (echo [preview] ERROR: Build failed. & pause & exit /b 1)
    docker run --rm -v "%~dp0data:/app/data" riverguard-tools matrix >nul
)

start "" "%~dp0data\scenario_preview.html"