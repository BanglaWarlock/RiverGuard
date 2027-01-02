@echo off
REM RiverGuard - update to the latest version and restart the stack.
REM Closes by itself when everything worked. Pauses only when something went wrong.
set "UPDATE_URL=https://github.com/BanglaWarlock/RiverGuard/archive/refs/heads/main.zip"
set "REPO_ROOT=%~dp0..\.."
set "SCRIPTS=%~dp0"
set "CORE_DIR=%~dp0..\core"

cd /d "%REPO_ROOT%"

:: A git clone is updated with git; unzipping over it would destroy uncommitted work.
if exist ".git" (
    echo [update] this folder is a git clone - use "git pull" instead. Nothing changed.
    pause
    exit /b 1
)

:: Check the download can be reached
curl -fsL -o nul --max-time 10 -I "%UPDATE_URL%" || (
    echo [update] cannot reach the download - check the internet connection. Nothing changed.
    pause
    exit /b 1
)

:: Download the zip
curl -fL -o update.zip "%UPDATE_URL%" || (
    echo [update] download failed - stack left running, nothing changed.
    del update.zip 2>nul
    pause
    exit /b 1
)

:: Extract the files
rmdir /s /q "RiverGuard-main" 2>nul
tar -xf update.zip || (
    echo [update] extraction failed - download was corrupt or interrupted.
    echo [update] stack left running, nothing changed.
    del update.zip 2>nul
    rmdir /s /q "RiverGuard-main" 2>nul
    pause
    exit /b 1
)

:: From here on the script files themselves are replaced, and cmd reads a .bat while it runs.
:: So everything that still has to happen is ONE parenthesised block: cmd reads the whole block first.
(
    robocopy "RiverGuard-main" "%REPO_ROOT%" /E /MOVE /NFL /NDL /NJH /NJS
    if errorlevel 8 (
        echo [update] copying the new files failed - the update is incomplete.
        del update.zip 2>nul
        rmdir /s /q "RiverGuard-main" 2>nul
        pause
        exit /b 1
    )
    del update.zip 2>nul
    rmdir /s /q "RiverGuard-main" 2>nul

    REM The stack cannot start without these three files. They are never part of the download.
    set "MISSING="
    for %%s in (parser api reporter) do (
        if not exist "%REPO_ROOT%\%%s\.env.docker" (
            set "MISSING=1"
            echo [update] missing: %%s\.env.docker
        )
    )
    if defined MISSING (
        echo [update] Files are updated, but the stack was NOT started.
        echo [update] In each folder above, copy .env.example to .env.docker and set the Docker values,
        echo [update] then run 0001_start_compose.bat
        pause
        exit /b 1
    )

    REM Rebuild first and swap the stack only if the build worked - see 0001_start_compose.bat.
    call "%SCRIPTS%0001_start_compose.bat"
    if errorlevel 1 (
        echo [update] files are updated but the stack was not restarted on the new version - see above.
        exit /b 1
    )

    docker build -q -t riverguard-tools "%CORE_DIR%" >nul
    if errorlevel 1 (
        echo [update] WARNING: tools image build failed - the previous tools image is kept.
        pause
        exit /b 1
    )
    echo [update] repository, compose stack and tools updated.
    exit /b 0
)
