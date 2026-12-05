@echo off
setlocal
cd /d "%~dp0"

python -m PyInstaller --noconfirm --clean ValidadorTopologico.spec
if errorlevel 1 exit /b %errorlevel%

echo.
echo Ejecutable creado en dist\ValidadorTopologico.exe
