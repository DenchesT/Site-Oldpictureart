@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto python
py -3 update_art_games.py %*
goto end
:python
python update_art_games.py %*
:end
pause
