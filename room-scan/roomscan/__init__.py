"""Room Scan: a cleaner films the flat with a phone, the Mac builds a 3D scan and Claude checks the cleaning."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINGBOT_DIR = ROOT / "lingbot-map"
MODEL_PATH = ROOT / "models" / "lingbot-map.pt"
DATA_DIR = ROOT / "data" / "scans"
