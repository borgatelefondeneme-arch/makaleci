#!/usr/bin/env bash
# Yayıncı — macOS başlatıcı (Finder'da çift tıklayın). İlk çalıştırmada sanal ortam kurar.
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Python 3 bulunamadı. Lütfen Python 3.10 veya üstünü kurun (python.org adresinden macOS yükleyicisi)."
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Python 3.10 veya üstü gerekli. Şu anki sürüm: $("$PY" --version 2>&1)"
  exit 1
fi
if [ ! -x ".venv/bin/python" ]; then
  echo "İlk kurulum yapılıyor (bir kez, birkaç dakika sürebilir)..."
  "$PY" -m venv .venv || { echo "Sanal ortam kurulamadı. Python'u python.org'dan yeniden kurmayı deneyin."; exit 1; }
  .venv/bin/python -m pip install --upgrade pip >/dev/null
fi
if [ ! -f ".venv/.kurulum_tamam" ] || [ requirements.txt -nt ".venv/.kurulum_tamam" ]; then
  .venv/bin/python -m pip install -r requirements.txt && touch .venv/.kurulum_tamam
fi
exec .venv/bin/python yayinci.py "$@"
