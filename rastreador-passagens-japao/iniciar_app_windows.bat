@echo off
REM Buscador de passagens - atalho para Windows. Clique duas vezes para abrir.
cd /d "%~dp0"
if not exist .venv (
  echo Primeira execucao: preparando o ambiente Python...
  py -3 -m venv .venv || python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\python -m streamlit run app.py
