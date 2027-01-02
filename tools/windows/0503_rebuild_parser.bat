@echo off
REM RiverGuard - rebuild the parser container from the latest local code.
REM Only the parser is touched: MongoDB, Redis and the MQTT broker keep running.
REM The image is built FIRST; if the build fails the running parser is left alone.
pushd "%~dp0..\.."

echo [parser] building the new image (the running parser is not touched yet)...
docker compose build parser
if errorlevel 1 (
    echo.
    echo [parser] BUILD FAILED - see the error above. The running parser was NOT touched.
    popd
    pause
    exit /b 1
)

REM A container started by the standalone 0500_run script has the same name; clear it so compose can take over.
docker rm -f riverguard-parser >nul 2>&1

docker compose up -d --no-deps parser
if errorlevel 1 (
    echo [parser] could not start - see above.
    popd
    pause
    exit /b 1
)
echo [parser] rebuilt and running on the latest code. Logs: 0501_logs_parser.bat
popd
exit /b 0
