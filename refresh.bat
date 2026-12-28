@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" set "PATH=%CD%\.venv\Scripts;%PATH%"
set "PYTHONUTF8=1"
rem Притянуть на сайт правку старого поста из канала.
rem Можно ввести номер поста, ссылку https://t.me/oldpictureart/1234,
rem адрес страницы (sisley-lug-1875.html) или кусок названия.
echo Какой пост обновить?
set "POST="
set /p "POST=Номер, ссылка t.me или кусок названия: "
if not defined POST exit /b 0
setlocal EnableDelayedExpansion
set "POST=!POST:"=!"
if not defined POST exit /b 0
if "!POST:~0,2!"=="--" goto :failed
python build_site.py --refresh "!POST!" %* || goto :failed
endlocal
echo.
echo Готово!
pause
exit /b 0
:failed
echo Обновление остановлено. Подробности выше.
pause
exit /b 1
