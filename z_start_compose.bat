@echo off
:: RiverGuard starts the compose stack.
:: Cleans up all containers then start the stack.
:: Only pauses when there is error.

:: Work in this directory
cd /d "%~dp0"

:: Call the stop script
call "%~dp0z_stop_compose.bat"

if errorlevel 1 (
    pause
    exit /b 1
)

:: Start the compose
:: Rebuilds parser and api every run.
docker compose build parser api
docker compose up --build -d

:: if there is an error, pause and exit with error code
if errorlevel 1 (
    pause
    exit /b 1
)

exit /b 0