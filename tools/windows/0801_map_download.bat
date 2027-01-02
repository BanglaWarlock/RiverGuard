@echo off
REM RiverGuard - offline map: download / update the map. Shows the plan and sizes first and asks "Download now? [y/N]".
REM The files go straight into api\web\maps; the website picks them up within a minute (no restart needed).
call "%~dp0_map_run.bat"
pause
