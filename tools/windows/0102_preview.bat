@echo off
setlocal
set "CORE_DIR=%~dp0..\core"
for %%I in ("%CORE_DIR%\data\scenario_preview.html") do set "HTML_FILE=%%~fI"

if not exist "%HTML_FILE%" (
    echo [preview] scenario_preview.html not found - generating first...
    if not exist "%CORE_DIR%\data" mkdir "%CORE_DIR%\data"
    docker build -q -t riverguard-tools "%CORE_DIR%" >nul || (echo [preview] ERROR: Build failed. & pause & exit /b 1)
    docker run --rm -v "%CORE_DIR%\data:/app/data" riverguard-tools preview >nul || (echo [preview] ERROR: Preview generation failed. & pause & exit /b 1)
)

powershell -NoProfile -Command "$p = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice' -ErrorAction SilentlyContinue).ProgId; $c = if ($p) { (Get-ItemProperty ('Registry::HKEY_CLASSES_ROOT\' + $p + '\shell\open\command') -ErrorAction SilentlyContinue).'(default)' } else { $null }; $browser = if ($c) { ($c -split [char]34)[1] } else { $null }; if ($browser -and (Test-Path $browser)) { Start-Process -FilePath $browser -ArgumentList ([char]34 + $env:HTML_FILE + [char]34) } else { Start-Process $env:HTML_FILE }"

exit /b 0