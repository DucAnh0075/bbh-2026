"""Kalender und Zuständige fürs Owner-Dashboard: echte Daten aus Datenpaket und Pipeline."""

from fastapi.testclient import TestClient

from app import server


def test_kalender_tag_und_woche():
    d = TestClient(server.app).get("/api/ops/kalender?tag=2026-11-28").json()
    assert d["tag"] == "2026-11-28" and len(d["wohnungen"]) >= 13
    arten = {t["art"] for t in d["termine"]}
    assert {"anreise", "abreise", "reinigung"} <= arten
    keller = next(t for t in d["termine"] if t["art"] == "abreise" and t["wer"] == "Tobias Keller")
    assert keller["bis"] == "11:00"
    assert any(b["gast"] == "Jensen Huang" for b in d["woche"]["buchungen"])
    assert len(d["woche"]["tage"]) == 7


def test_zustaendige_pro_wohnung():
    d = TestClient(server.app).get("/api/ops/zustaendige").json()
    spree = next(w for w in d["wohnungen"] if w["name"] == "Spreeufer Apartment 4")
    rollen = {r["label"]: r["name"] for r in spree["rollen"]}
    assert rollen["Field Ops"] == "Sophie Wendt" and rollen["Hausverwaltung"] == "Lars Neumann"
    assert spree["eigentuemer"]["name"] == "Spreeufer Wohnen GmbH"
    lind = next(w for w in d["wohnungen"] if w["name"] == "Lindenhof Studio 11")
    assert "300" in lind["eigentuemer"]["regel"]
    assert {p["gruppe"] for p in d["personen"]} >= {"Partner", "Arbio-Team", "Hausverwaltung", "Eigentümer"}
