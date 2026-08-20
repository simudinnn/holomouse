@echo off
cd /d "%~dp0"
echo Instaliram potrebne pakete za HoloMouse...
python -m pip install --upgrade pip
if errorlevel 1 goto error
python -m pip install -r requirements.txt
if errorlevel 1 goto error
echo.
echo Instalacija je zavrsena. Pokrenite pokreni.bat
pause
exit /b 0

:error
echo.
echo Instalacija nije uspjela. Provjerite internetsku vezu.
pause
exit /b 1
