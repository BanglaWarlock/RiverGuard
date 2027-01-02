@echo off
REM RiverGuard - offline map: show what WOULD be downloaded and how big it is. Downloads nothing, changes nothing.
REM (needs internet to ask the map server for sizes)
call "%~dp0_map_run.bat" --estimate
for %%I in ("%~dp0..\core\data\map_areas.txt") do echo [map] Your list of places (open it in any editor, change the first number, save): %%~fI
pause
