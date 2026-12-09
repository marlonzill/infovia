@echo off
cd /d "%~dp0"
echo Verificando Python e instalando dependencias...
python -m pip install streamlit openpyxl pandas playwright
python -m streamlit run app_contratos.py
if errorlevel 1 (
    py -m pip install streamlit openpyxl pandas playwright
    py -m streamlit run app_contratos.py
)
pause
