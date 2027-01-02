@echo off
:: RiverGuard - start the compose stack on the latest code.
::
::   1. Builds the images FIRST, while the old stack is still running.
::   2. Build worked           -> stops the old stack, starts the new one.
::      Build failed, running  -> the running stack is left alone (still the previous build).
::      Build failed, stopped  -> asks whether to start the PREVIOUS build instead.
::
::   0001_start_compose.bat old    skip the build, start the previous images
::
:: Closes by itself when everything worked. Pauses only when there is an error.

cd /d "%~dp0..\.."

:: Docker must be installed and running. Docker Desktop takes a while to boot, so wait for it.
where docker >nul 2>&1 || (
    echo [start] Docker is not installed.
    pause
    exit /b 1
)
docker info >nul 2>&1 && goto docker_ready
echo [start] Starting Docker Desktop, this can take a few minutes...
start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
for /l %%i in (1,1,36) do (
    timeout /t 5 /nobreak >nul
    docker info >nul 2>&1 && goto docker_ready
)
echo [start] Docker did not start. Open Docker Desktop, wait until it is running, then run this again.
pause
exit /b 1

:docker_ready
if /i "%~1"=="old" goto bringup_old

echo [start] Building images - the running stack is not touched yet...
docker compose build
if errorlevel 1 goto build_failed

call "%~dp00002_stop_compose.bat"
docker compose up -d
if errorlevel 1 (
    echo [start] docker compose up failed - see above.
    pause
    exit /b 1
)
echo [start] stack running on the new build.
exit /b 0

:build_failed
echo.
echo [start] BUILD FAILED - see the error above.
echo [start] Usual causes: no internet while a package or base image changed, or a
echo [start] problem in the latest code or requirements.
docker ps --filter "name=riverguard-api" --filter "status=running" --format "{{.Names}}" | find "riverguard-api" >nul
if not errorlevel 1 (
    echo [start] The running stack was NOT touched and keeps using the previous build.
    pause
    exit /b 1
)
echo [start] The stack is not running.
set "ANS="
set /p ANS=Start it with the PREVIOUS build instead? [y/N]: 
if /i "%ANS%"=="y" goto bringup_old
echo [start] Nothing started.
pause
exit /b 1

:bringup_old
call "%~dp00002_stop_compose.bat"
docker compose up -d --no-build
if errorlevel 1 (
    echo [start] Could not start the previous build - probably no previous images exist.
    echo [start] Nothing is running. Fix the build error, then run this script again.
    pause
    exit /b 1
)
echo [start] stack running on the PREVIOUS build.
exit /b 0
