#!/usr/bin/env bash
# Instala as dependências (na primeira vez) e inicia o sistema.
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi
if ! cmp -s requirements.txt .venv/requisitos-instalados.txt; then
  .venv/bin/pip install -r requirements.txt && cp requirements.txt .venv/requisitos-instalados.txt
fi
exec .venv/bin/python -m cartorio "$@"
