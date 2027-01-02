@echo off
REM RiverGuard - rebuild the reporter container from the latest local code.
REM Only the reporter is touched: everything else keeps running.
REM The image is built FIRST; if the build fails the running reporter is left alone.
pushd "%~dp0..\.."

echo [reporter] building the new image (the running reporter is not touched yet)...
docker compose build reporter
if errorlevel 1 (
    echo.
    echo [reporter] BUILD FAILED - see the error above. The running reporter was NOT touched.
    popd
    pause
    exit /b 1
)

REM A container started by the standalone 0700_run script has the same name; clear it so compose can take over.
docker rm -f riverguard-reporter >nul 2>&1

docker compose up -d --no-deps reporter
if errorlevel 1 (
    echo [reporter] could not start - see above.
    popd
    pause
    exit /b 1
)
echo [reporter] rebuilt and running on the latest code. Logs: 0701_logs_reporter.bat
popd
exit /b 0
