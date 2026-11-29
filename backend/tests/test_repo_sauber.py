"""Task 52: Repo-Wächter Fassung 4 (Spec §11, Öffentliches Repo).

Prüft, dass keine Namen, IDs, Codes oder Mail-Betreffs aus dem privaten Datenpaket in
getrackten Dateien unter `backend/` stehen (ausgenommen historische Plan-/Spec-Dateien
unter `docs/superpowers/` und gebaute HTML-Dateien).
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from pipeline.einstellungen import REPO

_CODE_RE = re.compile(r"(?<![0-9A-Za-z])\d{4,}#?(?![0-9A-Za-z])")


def _paket_begriffe(pack_dir: Path) -> set[str]:
    basis = pack_dir / "data" if (pack_dir / "data" / "reservations.json").exists() else pack_dir
    begriffe: set[str] = set()
    for r in json.loads((basis / "reservations.json").read_text(encoding="utf-8")):
        if rid := r.get("resourceId"):
            begriffe.add(rid)
        g = r.get("guest") or {}
        name = f"{g.get('firstName', '')} {g.get('lastName', '')}".strip()
        if len(name) >= 5:
            begriffe.add(name)
    for u in json.loads((basis / "units.json").read_text(encoding="utf-8")):
        if uid := u.get("resourceId"):
            begriffe.add(uid)
        n = (u.get("profile") or {}).get("name") or ""
        if len(n) >= 6:
            begriffe.add(n)
    for p in json.loads((basis / "people.json").read_text(encoding="utf-8")):
        n = p.get("name") or ""
        if len(n) >= 6 and p.get("type") in ("Owner", "Cleaner", "Technician", "Employee"):
            begriffe.add(n)
    sl_raw = json.loads((basis / "smart_locks.json").read_text(encoding="utf-8"))
    for c in (sl_raw.get("codes", []) if isinstance(sl_raw, dict) else []):
        if isinstance(c, dict) and c.get("code") and len(str(c["code"])) >= 4:
            begriffe.add(str(c["code"]))
    for m in json.loads((basis / "emails.json").read_text(encoding="utf-8")):
        subj = (m.get("subject") or "").strip()
        if len(subj) >= 12:
            begriffe.add(subj)
    return {b for b in begriffe if b and len(b) >= 4}


@pytest.mark.paket
def test_kein_pakettext_im_repo(pack_dir):
    begriffe = _paket_begriffe(pack_dir)
    tracked = subprocess.check_output(
        ["git", "-C", str(REPO), "ls-files", "."], text=True
    ).splitlines()
    treffer = []
    for rel in tracked:
        if rel.endswith(".html") or rel.startswith("docs/superpowers/"):
            continue
        pfad = REPO / rel
        if not pfad.is_file():
            continue
        txt = pfad.read_text(encoding="utf-8", errors="ignore")
        for b in begriffe:
            if b in txt:
                treffer.append((rel, len(b)))
                break
    assert not treffer, f"Paket-Inhalt in getrackten Dateien gefunden: {treffer}"


def test_keine_paket_ids_in_szenarien():
    """Läuft auch ohne Paket: Szenarien unter szenarien/paket/ enthalten nie `unt-`/`rsv-`."""
    paket = REPO / "szenarien" / "paket"
    for datei in sorted(paket.glob("*.json")) if paket.is_dir() else []:
        txt = datei.read_text(encoding="utf-8")
        assert "unt-" not in txt and "rsv-" not in txt, f"Paket-ID in {datei.name}"
