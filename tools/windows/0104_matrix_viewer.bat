@echo off
setlocal
set CORE_DIR=%~dp0..\core

if not exist "%CORE_DIR%\data" mkdir "%CORE_DIR%\data"
docker build -q -t riverguard-tools "%CORE_DIR%" >nul || (echo [matrix] ERROR: Build failed. & pause & exit /b 1)

docker run --rm ^
    -v "%CORE_DIR%\data:/app/data" ^
    riverguard-tools matrix

pause
exit /b 0