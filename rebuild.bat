@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" set "PATH=%CD%\.venv\Scripts;%PATH%"
set "PYTHONUTF8=1"
echo Пересборка страниц из posts_meta.json (без Telegram)...
python rebuild_pages.py %* || goto :failed
python preflight.py || goto :failed
echo.
echo Готово. Изменения сохранены локально. Отправка через VS Code.
pause
exit /b 0
:failed
echo Пересборка остановлена. Подробности выше.
pause
exit /b 1
