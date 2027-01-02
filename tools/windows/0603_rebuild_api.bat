@echo off
REM RiverGuard - rebuild the api container from the latest local code.
REM Only the api is touched: MongoDB, Redis and the MQTT broker keep running.
REM The image is built FIRST; if the build fails the running api is left alone.
pushd "%~dp0..\.."

echo [api] building the new image (the running api is not touched yet)...
docker compose build api
if errorlevel 1 (
    echo.
    echo [api] BUILD FAILED - see the error above. The running api was NOT touched.
    popd
    pause
    exit /b 1
)

REM A container started by the standalone 0600_run script has the same name; clear it so compose can take over.
docker rm -f riverguard-api >nul 2>&1

docker compose up -d --no-deps api
if errorlevel 1 (
    echo [api] could not start - see above.
    popd
    pause
    exit /b 1
)
echo [api] rebuilt and running on the latest code. Logs: 0601_logs_api.bat
popd
exit /b 0
