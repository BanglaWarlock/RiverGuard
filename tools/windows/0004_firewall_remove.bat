@echo off
REM RiverGuard - remove the firewall rules made by 0003_firewall_allow.bat.
REM Firewall changes need administrator rights: ask for them if this window has none.
net session >nul 2>&1
if errorlevel 1 (
    echo [firewall] asking for administrator rights...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

netsh advfirewall firewall delete rule name="RiverGuard web"
netsh advfirewall firewall delete rule name="RiverGuard MQTT"
echo [firewall] RiverGuard rules removed.
pause
