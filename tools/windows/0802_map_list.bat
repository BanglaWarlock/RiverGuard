@echo off
REM RiverGuard - offline map: show which extra detailed places are switched on (the world to zoom 5 and Kuching
REM to zoom 15 are always there).
call "%~dp0_map_run.bat" list
for %%I in ("%~dp0..\core\data\map_areas.txt") do echo [map] Your list of places (open it in any editor, change the first number, save): %%~fI
pause
