@echo off
setlocal
set "PYTHONUTF8=1"
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" set "PATH=%CD%\.venv\Scripts;%PATH%"
python build_site.py %* || goto :failed
echo Готово!
pause
exit /b 0
:failed
echo Обновление остановлено. Подробности выше.
pause
exit /b 1
