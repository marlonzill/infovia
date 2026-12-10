@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title Empacotador - InfoVia Automacoes (.exe)

echo ============================================================
echo   EMPACOTADOR AUTOMATICO - INFOVIA AUTOMACOES (.EXE)
echo ============================================================
echo.

REM 1. Localizar Python
set PYTHON_CMD=
where python >nul 2>&1
if %errorlevel%==0 (
    set PYTHON_CMD=python
) else (
    where py >nul 2>&1
    if %errorlevel%==0 (
        set PYTHON_CMD=py
    )
)

if "%PYTHON_CMD%"=="" (
    echo [ERRO] Python nao encontrado no sistema.
    echo Instale o Python 3.10+ em https://www.python.org/downloads/
    echo Marque a opcao "Add Python to PATH" durante a instalacao.
    pause
    exit /b 1
)

echo [1/5] Criando ambiente virtual isolado (.venv)...
if not exist ".venv\Scripts\python.exe" (
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERRO] Falha ao criar o ambiente virtual.
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"

echo [2/5] Atualizando pip e instalando dependencias...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERRO] Falha ao instalar pacotes do requirements.txt.
    pause
    exit /b 1
)

echo [3/5] Garantindo navegador Chromium do Playwright...
python -m playwright install chromium

echo [4/5] Limpando builds anteriores...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"
if exist "InfoViaContratos.spec" del /f /q "InfoViaContratos.spec"
if exist "InfoViaAutomacoes.spec" del /f /q "InfoViaAutomacoes.spec"

echo [5/5] Gerando executavel unico sem janela de terminal (--onefile --noconsole)...
python -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --noconsole ^
    --name "InfoViaAutomacoes" ^
    --collect-all customtkinter ^
    --collect-submodules pdfminer ^
    --hidden-import openpyxl ^
    --hidden-import pdfplumber ^
    --hidden-import requests ^
    --hidden-import PIL._tkinter_finder ^
    --hidden-import playwright.sync_api ^
    main.py

if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao empacotar o executavel com PyInstaller.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   SUCESSO! Executavel gerado em:
echo   %~dp0dist\InfoViaAutomacoes.exe
echo ============================================================
echo.
echo Dica: Voce pode copiar o arquivo InfoViaAutomacoes.exe para
echo qualquer computador Windows com Chrome, Edge ou Chromium.
echo.
pause
