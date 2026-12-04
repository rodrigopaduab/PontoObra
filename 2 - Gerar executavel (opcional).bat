@echo off
chcp 65001 >nul
title Gerar PontoObra.exe
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Abra primeiro o "1 - Abrir o programa.bat" para preparar o ambiente.
    pause
    exit /b 1
)
echo Gerando PontoObra.exe (leva alguns minutos)...
".venv\Scripts\python.exe" -m pip install pyinstaller -q
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --windowed --name PontoObra --icon icone.ico app.py
if errorlevel 1 (
    echo Erro ao gerar o executavel.
    pause
    exit /b 1
)
copy /y "dist\PontoObra.exe" "%~dp0PontoObra.exe" >nul
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
del /q PontoObra.spec 2>nul
echo.
echo Pronto: PontoObra.exe esta nesta pasta.
pause
