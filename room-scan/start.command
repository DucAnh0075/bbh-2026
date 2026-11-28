#!/bin/bash
# Startet Room Scan. Doppelklick im Finder genügt.
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Bitte zuerst einmal ./setup.sh ausführen."; read -r -p "Enter zum Schließen"; exit 1
fi
exec .venv/bin/python -m roomscan.server
