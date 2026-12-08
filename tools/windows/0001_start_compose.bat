@echo off
:: RiverGuard starts the compose stack.
:: Cleans up all containers then starts the stack.
:: Only pauses when there is error.

cd /d "%~dp0..\.."

:: Call the stop script
call "%~dp00002_stop_compose.bat"
if errorlevel 1 (
    pause
    exit /b 1
)

:: Rebuilds parser and api every run and starts stack
docker compose build parser api
docker compose up --build -d

if errorlevel 1 (
    pause
    exit /b 1
)

exit /b 0