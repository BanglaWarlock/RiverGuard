@echo off
REM RiverGuard - update to the latest version and restart the stack.
set UPDATE_URL=https://github.com/BanglaWarlock/RiverGuard/archive/refs/heads/main.zip
set REPO_ROOT=%~dp0..\..

cd /d "%REPO_ROOT%"

:: Check internet connection
curl -s -o nul --max-time 10 -I "%UPDATE_URL%" || (
    echo [update] no internet connection - stack left running, nothing changed.
    pause
    exit /b 1
)

:: Download the zip
curl -L -o update.zip "%UPDATE_URL%" || (
    echo [update] download failed - stack left running, nothing changed.
    del update.zip 2>nul
    pause
    exit /b 1
)

:: Extract the files
tar -xf update.zip || (
    echo [update] extraction failed - download was corrupt or interrupted.
    echo [update] stack left running, nothing changed.
    del update.zip 2>nul
    rmdir /s /q "RiverGuard-main" 2>nul
    pause
    exit /b 1
)

:: Move files to repo root
robocopy "RiverGuard-main" "%REPO_ROOT%" /E /MOVE /NFL /NDL /NJH /NJS

del update.zip 2>nul
rmdir /s /q "RiverGuard-main" 2>nul

:: Restart compose stack and rebuild standalone tool/reporter images
call "%~dp00001_start_compose.bat" || exit /b 1
docker build -q -t riverguard-tools "%~dp0..\core" >nul
docker build -q -t riverguard-reporter "%REPO_ROOT%\reporter" >nul

echo [update] repository, compose stack, tools, and reporter updated.
exit /b 0