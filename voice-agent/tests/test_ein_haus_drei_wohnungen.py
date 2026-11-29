"""End-to-End-Prüfung des Demo-Cases „Ein Haus, drei Wohnungen“ (12 Schritte + Live-Voice-Brücke)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT.parent / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.bruecke_echt import Echt  # noqa: E402


def test_ein_haus_drei_wohnungen_komplett():
    os.environ["ARBIO_PACK_DIR"] = str(ROOT / "data" / "arbio")
    e = Echt()
    init, _ = e.szenario({"name": "ein_haus_drei_wohnungen", "neu": True})
    assert init["name"] == "ein_haus_drei_wohnungen"
    assert init["gesamt"] == 12
    assert init["verfuegbar"][0] == "ein_haus_drei_wohnungen"

    # Schritt 1 (08:10): Gast B Heizung kalt -> Wohnung B rot
    s1, _ = e.szenario({"schritt": True})
    v1 = e.vorgang(s1["fokus_vorgang_id"])
    assert v1["haus_lage"]["status"] == "rot"
    assert any(w["kuerzel"] == "B" and w["status"] == "rot" for w in v1["haus_lage"]["wohnungen"])

    # Schritt 2 (08:40): Gast C auch kalt -> Haus orange (Cluster, 2 Meldungen)
    s2, _ = e.szenario({"schritt": True})
    v2 = e.vorgang(s2["fokus_vorgang_id"])
    assert v2["haus_lage"]["status"] == "orange"
    assert "Cluster" in v2["haus_lage"]["hinweis"]

    # Schritt 3 (08:45): Gebäude-Ticket -> B & C als Kinder, Wohnung A betroffen (noch keine Meldung)
    s3, _ = e.szenario({"schritt": True})
    v3 = e.vorgang(s3["fokus_vorgang_id"])
    assert v3["fallart"] == "gebaeude"
    assert any(w["kuerzel"] == "A" and w["status"] == "betroffen" for w in v3["haus_lage"]["wohnungen"])
    assert len(v3["haus_lage"]["kinder_vids"]) == 2

    # Schritt 4 (10:00): Gast A Fernseher -> Lager-Treffer Wien (-1 Bestand, 0 € Kauf, vor Ort)
    s4, _ = e.szenario({"schritt": True})
    v_tv = e.vorgang(s4["fokus_vorgang_id"])
    assert v_tv["titel"] == "Fernseher defekt"
    assert v_tv["haus_lage"] is None  # kein irrelevantes Haus-Widget!
    lw = v_tv["lager_widget"]
    assert lw is not None
    assert lw["teil"] == "Fernseher"
    assert lw["delta"] == -1
    assert lw["bestand_neu"] == 0
    assert lw["kauf_betrag_eur"] == 0
    assert lw["vor_ort"] is True

    # Schritt 5 (10:05): Gast A Fenster (Anruf) -> Handwerker + Kalendertermin + 180 € Obligo
    s5, _ = e.szenario({"schritt": True})
    v_win = e.vorgang(s5["fokus_vorgang_id"])
    assert v_win["titel"] == "Fenster defekt"
    assert v_win["finanzen"]["zugesagt_eur"] == 180.0
    assert any(
        k["aktion"] == "termin"
        for t in v_win["tickets"]
        for k in (t.get("kinder") or [])
    )

    # Schritt 6 (10:40): Gast A „Fenster geht wieder“ -> Rückbau: Termin & Auftrag weg, Gegenbuchung = 0 €
    s6, _ = e.szenario({"schritt": True})
    v_win2 = e.vorgang(s6["fokus_vorgang_id"])
    assert v_win2["status"] == "erledigt"
    assert v_win2["finanzen"]["zugesagt_eur"] == 0.0
    assert len(v_win2["finanzen"]["buchungen"]) == 2
    assert any(b["betrag_eur"] == -180.0 and b["bezug"] for b in v_win2["finanzen"]["buchungen"])

    # Schritt 7 (10:45): Bücher-Check
    s7, _ = e.szenario({"schritt": True})
    assert s7["schritt"] == 7

    # Schritt 8 (11:00): Proaktive Nachricht an Gast A
    s8, _ = e.szenario({"schritt": True})
    v_geb = e.vorgang(s8["fokus_vorgang_id"])
    assert v_geb["proaktiv_nachrichten"]
    assert "heating working" in v_geb["proaktiv_nachrichten"][0]["text"].lower()

    # Schritt 9 (11:04): Gast A bestätigt kalt -> Wohnung A rot, Kind von Gebäude-Ticket
    s9, _ = e.szenario({"schritt": True})
    v_a = e.vorgang(s9["fokus_vorgang_id"])
    assert v_a["ursache"] == v3["id"]
    assert any(w["kuerzel"] == "A" and w["status"] == "rot" for w in v_a["haus_lage"]["wohnungen"])
    assert v_a["auslastung"] is None  # erst bei Umzugsprüfung in Schritt 10!

    # Schritt 10 (11:06): Stadt-Auslastung Wien + Hold + Umzugsangebot
    s10, _ = e.szenario({"schritt": True})
    v_a10 = e.vorgang(s10["fokus_vorgang_id"])
    assert v_a10["weg"]["aktuell"] == "umzug"
    assert v_a10["auslastung"] and len(v_a10["auslastung"]) == 4
    gewaehlt = [x for x in v_a10["auslastung"] if x["gewaehlt"]]
    assert len(gewaehlt) == 1 and gewaehlt[0]["name"] == "Donaukanal Suite"
    assert v_a10["umzug_stand"]["hold"] == "ausgefuehrt"
    assert v_a10["umzug_stand"]["angebot"] == "erledigt"

    # Schritt 11 (11:10): Gast A „Yes, we'll move.“ -> Reinigung & Bezugscheck
    s11, _ = e.szenario({"schritt": True})
    v_a11 = e.vorgang(s11["fokus_vorgang_id"])
    assert v_a11["umzug_stand"]["reinigung"] == "ausgefuehrt"

    # Schritt 12 (11:12): Bezugscheck bestätigt -> Hold wird Buchung, Codes aktiv, Haus X grün
    s12, _ = e.szenario({"schritt": True})
    v_a12 = e.vorgang(s12["fokus_vorgang_id"])
    assert v_a12["umzug_stand"]["umgezogen"] is True
    assert v_a12["umzug_stand"]["umbuchung"] == "erledigt"
    assert v_a12["umzug_stand"]["codes"] == "erledigt"
    assert v_a12["haus_lage"]["status"] == "gruen"
