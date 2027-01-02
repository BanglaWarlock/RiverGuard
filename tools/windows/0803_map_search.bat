@echo off
REM RiverGuard - offline map: find a country or city in the list (shows its current number).
REM It first prints every country you can type, then asks for a word.
setlocal
call "%~dp0_map_run.bat" names
echo.
set /p WORD=Part of a country or city name (for example thai), Enter to cancel: 
if "%WORD%"=="" (echo Nothing typed. & pause & exit /b 0)
call "%~dp0_map_run.bat" list "%WORD%"
pause
