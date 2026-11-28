#!/bin/bash
# Einmalig ausführen: installiert Python-Umgebung und lädt das 3D-Modell (4,6 GB).
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(uname -s)" != "Darwin" ] || [ "$(uname -m)" != "arm64" ]; then
  echo "Hinweis: gebaut für Macs mit Apple-Chip (M1 bis M5). Auf anderen Rechnern läuft es nur langsam auf der CPU."
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "→ uv installieren (Python-Paketmanager)"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "→ Python-Umgebung anlegen"
uv venv --python 3.12 --allow-existing .venv
VIRTUAL_ENV=.venv uv pip install -r requirements.txt -e ./lingbot-map

mkdir -p models
if [ ! -f models/lingbot-map.pt ]; then
  echo "→ 3D-Modell herunterladen (4,6 GB, lässt sich bei Abbruch fortsetzen)"
  curl -L --fail -C - -o models/lingbot-map.pt.part \
    https://huggingface.co/robbyant/lingbot-map/resolve/main/lingbot-map.pt
  mv models/lingbot-map.pt.part models/lingbot-map.pt
fi

[ -f .env ] || cp .env.example .env
chmod +x start.command
echo
echo "Fertig. Jetzt den Anthropic-Schlüssel in .env eintragen und start.command doppelklicken."
