@echo off
REM RiverGuard - let other computers on the SAME network reach the website (8000) and the MQTT broker (1883).
REM MongoDB and Redis are NOT opened. The MQTT broker accepts anyone without a password, so only run this
REM on a network you trust. Undo with 0004_firewall_remove.bat.
REM Firewall changes need administrator rights: ask for them if this window has none.
net session >nul 2>&1
if errorlevel 1 (
    echo [firewall] asking for administrator rights...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

netsh advfirewall firewall delete rule name="RiverGuard web" >nul 2>&1
netsh advfirewall firewall delete rule name="RiverGuard MQTT" >nul 2>&1
netsh advfirewall firewall add rule name="RiverGuard web" dir=in action=allow protocol=TCP localport=8000 remoteip=localsubnet
if errorlevel 1 goto failed
netsh advfirewall firewall add rule name="RiverGuard MQTT" dir=in action=allow protocol=TCP localport=1883 remoteip=localsubnet
if errorlevel 1 goto failed
echo [firewall] ports 8000 and 1883 are open to this computer's local networks only.
pause
exit /b 0

:failed
echo [firewall] could not add the rule - see the message above.
pause
exit /b 1
