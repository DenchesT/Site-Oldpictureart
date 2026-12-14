@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
echo Пересборка страниц из posts_meta.json (без Telegram)...
python rebuild_pages.py %* || goto :failed
echo.
echo Готово!
pause
exit /b 0
:failed
echo Пересборка остановлена. Подробности выше.
pause
exit /b 1
