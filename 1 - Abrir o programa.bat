@echo off
chcp 65001 >nul
title PontoObra
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" goto abrir

call :procurar
if not defined PY goto sempython
goto preparar

:procurar
rem Testa de verdade cada opcao (o "python" da Microsoft Store e so um atalho e falha)
set "PY="
py -3 -c "import venv" >nul 2>nul && set "PY=py -3" && exit /b
python -c "import venv" >nul 2>nul && set "PY=python" && exit /b
for %%V in (313 312 311 310) do (
    if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
        set "PY="%LocalAppData%\Programs\Python\Python%%V\python.exe""
        exit /b
    )
)
exit /b

:sempython
echo.
echo O Python nao esta instalado neste computador. Ele e necessario para rodar o programa.
choice /c SN /m "Instalar agora automaticamente pelo winget da Microsoft"
if errorlevel 2 goto manual
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :procurar
if not defined PY goto manual
goto preparar

:manual
echo.
echo Instale pelo site https://www.python.org/downloads/  - marque "Add python.exe to PATH"
echo e depois abra este arquivo de novo.
pause
exit /b 1

:preparar
echo Preparando o programa pela primeira vez - so acontece uma vez, precisa de internet...
if exist ".venv" rmdir /s /q ".venv"
%PY% -m venv .venv
if errorlevel 1 goto erro
".venv\Scripts\python.exe" -m pip install --upgrade pip -q

:abrir
rem instala ou atualiza os componentes quando o requirements.txt muda (ex.: depois de uma atualizacao)
fc /b "requirements.txt" ".venv\requisitos_instalados.txt" >nul 2>nul
if errorlevel 1 (
    echo Instalando componentes do programa - precisa de internet...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt -q
    if errorlevel 1 goto erro
    copy /y "requirements.txt" ".venv\requisitos_instalados.txt" >nul
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0app.py"
exit /b 0

:erro
echo.
echo Deu erro na preparacao. Confira a internet e tente de novo.
echo Se continuar, apague a pasta .venv e abra este arquivo outra vez.
pause
exit /b 1
