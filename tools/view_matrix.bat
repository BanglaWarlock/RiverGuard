@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0data" mkdir "%~dp0data"
docker build -q -t riverguard-tools . >nul || (echo [matrix] ERROR: Build failed. & pause & exit /b 1)

docker run --rm ^
    -v "%~dp0data:/app/data" ^
    riverguard-tools matrix

pause