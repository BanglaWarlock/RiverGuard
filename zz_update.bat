@echo off
REM RiverGuard - update to the latest version and restart the stack.
REM Downloads the repository zip (no git needed), extracts over the
REM current files (local .env.docker files and data folders survive -
REM they are not in the zip), rebuilds images, restarts the stack.
REM The running stack is NOT stopped until the new code is fully
REM downloaded and verified - any earlier failure leaves the old
REM stack running untouched.

:: Where to downlaod from
set UPDATE_URL=https://github.com/BanglaWarlock/RiverGuard/archive/refs/heads/main.zip

cd /d "%~dp0"

:: Checks for internet connection
curl -s -o nul --max-time 10 -I "%UPDATE_URL%" || (
    echo [update] no internet connection - stack left running, nothing changed.
    pause
    exit /b 1
)

:: Downloads the zip
curl -L -o update.zip "%UPDATE_URL%" || (
    echo [update] download failed - stack left running, nothing changed.
    del update.zip 2>nul
    pause
    exit /b 1
)

:: extract the files
tar -xf update.zip || (
    echo [update] extraction failed - download was corrupt or interrupted.
    echo [update] stack left running, nothing changed.
    del update.zip 2>nul
    rmdir "RiverGuard-main" 2>nul
    pause
    exit /b 1
)

:: Move files to folder
robocopy "RiverGuard-main" . /E /MOVE /NFL /NDL /NJH /NJS

del update.zip
rmdir "RiverGuard-main" 2>nul

:: Start compose natively stops stack it so call it directly
call z_start_compose.bat

exit /b 0