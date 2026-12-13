#!/usr/bin/env bash
# Buscador de passagens - atalho para Mac/Linux. Rode: ./iniciar_app_mac_linux.sh
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Primeira execução: preparando o ambiente Python..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python -m streamlit run app.py
