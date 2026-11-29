"""Beispielmodus der Brücke: /api/pipeline/* aus backend/docs/api-beispiel/. Owner: Session 2.

Lädt `vorgang.json` (V1) und `vorgang-freigabe.json` (V2, offene Freigabe) in eine Arbeitskopie im Speicher. Klicks
ändern die Kopie und erzeugen Ereignisse für /strom, damit die Oberfläche ohne Backend gebaut und getestet werden
kann. `zuruecksetzen()` lädt die Dateien neu. Alles hier ist erfundene Miniwelt, nichts aus dem Datenpaket.

Jede ändernde Methode gibt (Antwort, Ereignisse) zurück; die Ereignisse verschickt der Router.
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app import bruecke_json as bj

ROOT = Path(__file__).resolve().parent.parent.parent  # Repo-Wurzel (bbh-2026/)
BEISPIEL_DIR = ROOT / "backend" / "docs" / "api-beispiel"
LAGER_DATEI = ROOT / "backend" / "beispieldaten" / "lager.json"
DATEIEN = ("vorgang.json", "vorgang-freigabe.json")
START = "2026-12-03T12:00:00+01:00"

# Ein Wächter-Fund mit Miniwelt-Werten (Bauplan V7: Schloss SN1 an Lindenweg 11, Akku 9 %).
WAECHTER = [{"art": "schloss_akku", "wohnung": {"id": "unt-mini00000005", "name": "Lindenweg 11",
                                                 "haus": "8002.8103.8203"},
             "erkannt_um": "2026-12-03T08:30:00+01:00", "unentdeckt_seit": "2026-12-02T22:10:00+01:00",
             "vorgang_id": None, "text": "Akku des Wohnungsschlosses bei 9 %"}]


class Fehler(Exception):
    """Erwarteter Fehler einer Anfrage: wird als {"fehler": text} mit `status` beantwortet."""

    def __init__(self, text: str, status: int = 400):
        super().__init__(text)
        self.text, self.status = text, status


def _ohne_hinweise(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not k.startswith("_")}


class Beispiel:
    modus = "beispiel"

    def __init__(self, ordner: Path = BEISPIEL_DIR):
        self.ordner = ordner
        self.zuruecksetzen()

    # ------------------------------------------------------------------ lesen

    def _laden(self) -> None:
        self._vorgaenge: dict[int, dict[str, Any]] = {}
        for name in DATEIEN:
            pfad = self.ordner / name
            if pfad.exists():
                v = _ohne_hinweise(json.loads(pfad.read_text(encoding="utf-8")))
                self._vorgaenge[int(v["id"])] = v
        self._zeilen: list[dict[str, Any]] = []
        for vid, v in self._vorgaenge.items():
            for text in v.get("protokoll") or []:
                self._zeilen.append(bj.protokoll_zeile(len(self._zeilen) + 1, text, vid))
        try:
            roh = json.loads(LAGER_DATEI.read_text(encoding="utf-8"))
            self._lager_start = {k: v for k, v in roh.items() if not k.startswith("_")}
        except (OSError, ValueError):
            self._lager_start = {}

    def jetzt(self) -> datetime:
        return self._jetzt

    def vorgaenge(self) -> list[dict[str, Any]]:
        return [bj.listeneintrag(v) for v in self._vorgaenge.values()]

    def vorgang(self, vid: int) -> dict[str, Any]:
        if vid not in self._vorgaenge:
            raise Fehler(f"Vorgang {vid} gibt es nicht", 404)
        return self._vorgaenge[vid]

    def abteilung(self, name: str) -> list[dict[str, Any]]:
        return bj.abteilung(self._vorgaenge.values(), name)

    def gast(self, reservierung_id: str) -> dict[str, Any]:
        return bj.gast(self._vorgaenge.values(), reservierung_id)

    def finanzen(self) -> dict[str, Any]:
        return bj.finanzen(self._vorgaenge.values())

    def lager(self) -> dict[str, Any]:
        bestand = dict(self._lager_start)
        bewegungen = []
        for v in self._vorgaenge.values():
            for t in bj.alle_tickets(v.get("tickets") or []):
                if t.get("aktion") == "lagerentnahme" and t.get("status") == "erledigt":
                    teil = (t.get("ergebnis") or "").split(" ")[0]
                    bestand[teil] = bestand.get(teil, 0) - 1
                    bewegungen.append({"zeit": None, "art": "entnahme", "teil": teil, "menge": 1,
                                       "ticket": t["id"], "vorgang_id": v["id"]})
        return {"bestand": bestand, "bewegungen": bewegungen}

    def waechter(self) -> list[dict[str, Any]]:
        return copy.deepcopy(WAECHTER)

    def protokoll(self, seit: int = 0) -> dict[str, Any]:
        return bj.protokoll(self._zeilen, seit)

    # ------------------------------------------------------------------ ändern

    def _zeile(self, art: str, text: str, vid: int | None) -> dict[str, Any]:
        roh = f"{self._jetzt:%H:%M}  {art:<9} {text}"
        z = bj.protokoll_zeile(len(self._zeilen) + 1, roh, vid)
        self._zeilen.append(z)
        if vid in self._vorgaenge:
            self._vorgaenge[vid].setdefault("protokoll", []).append(roh)
        return z

    def _ticket(self, body: dict[str, Any]) -> tuple[dict, dict]:
        tid = str(body.get("id") or "").strip()
        if not tid:
            raise Fehler("Feld id fehlt")
        hit = bj.ticket_finden(self._vorgaenge.values(), tid)
        if hit is None:
            raise Fehler(f"Ticket {tid} gibt es nicht", 404)
        return hit

    @staticmethod
    def _schluessel(tid: str) -> str:
        return tid.split("/", 1)[1] if "/" in tid else tid

    def ticket(self, aktion: str, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        v, t = self._ticket(body)
        absender = body.get("absender") or "Oberfläche"
        vid = v["id"]
        offen = [f for f in v.get("freigaben_offen") or [] if f.get("ticket_id") == t["id"]]
        if aktion == "erledigt":
            if t["status"] == "zurueckgezogen":
                raise Fehler("Ticket ist zurückgezogen")
            t["status"], t["geaendert"] = "erledigt", True
            if body.get("text"):
                t["notiz"] = body["text"]
            z = self._zeile("ERLEDIGT", f"{self._schluessel(t['id'])} ({absender})", vid)
            art = "ticket"
        elif aktion == "freigeben":
            if t["status"] != "wartet_freigabe" and not offen:
                raise Fehler("Ticket wartet nicht auf Freigabe")
            betrag = body.get("betrag_eur") if body.get("betrag_eur") is not None else t.get("betrag_eur")
            t["status"], t["geaendert"] = "ausgefuehrt", True
            t["freigabe"] = {"von": absender, "zeit": self._jetzt.isoformat(), "betrag_eur": betrag,
                             "umfang": "einmal"}
            for k in t.get("kinder") or []:
                if k.get("status") == "offen":
                    k["status"] = "ausgefuehrt"
                    if k.get("aktion") == "buchung" and k.get("betrag_eur"):
                        f = v.setdefault("finanzen", {"zugesagt_eur": 0, "gebucht_eur": 0, "buchungen": []})
                        f["zugesagt_eur"] = (f.get("zugesagt_eur") or 0) + k["betrag_eur"]
                        f.setdefault("buchungen", []).append({"zeit": self._jetzt.isoformat(), "art": "obligo",
                                                              "betrag_eur": k["betrag_eur"], "ticket": k["id"],
                                                              "bezug": None})
            v["freigaben_offen"] = [f for f in v.get("freigaben_offen") or [] if f not in offen]
            z = self._zeile("FREIGABE", f"{self._schluessel(t['id'])} freigegeben von {absender}"
                            + (f": {betrag:.0f} €" if isinstance(betrag, (int, float)) else ""), vid)
            art = "freigabe"
        elif aktion == "ablehnen":
            if t["status"] != "wartet_freigabe" and not offen:
                raise Fehler("Ticket wartet nicht auf Freigabe")
            grund = body.get("text") or "abgelehnt"
            t["status"], t["grund"], t["geaendert"] = "zurueckgezogen", f"abgelehnt: {grund}", True
            for k in t.get("kinder") or []:
                if k.get("status") == "offen":
                    k["status"], k["grund"] = "zurueckgezogen", "Eltern-Ticket abgelehnt"
            v["freigaben_offen"] = [f for f in v.get("freigaben_offen") or [] if f not in offen]
            z = self._zeile("ZURÜCK", f"{self._schluessel(t['id'])}, weil abgelehnt ({absender}): {grund}", vid)
            art = "freigabe"
        else:
            raise Fehler(f"unbekannte Aktion {aktion}", 404)
        ereignisse = [{"art": art, "vorgang_id": vid, "ticket_id": t["id"], "status": t["status"]},
                      {"art": "protokoll", "vorgang_id": vid, "nr": z["nr"]}]
        return {"ok": True, "ticket": t, "zeilen": [z]}, ereignisse

    def signal(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        fehlt = [k for k in ("quelle", "absender", "rolle") if not body.get(k)]
        if fehlt:
            raise Fehler("Felder fehlen: " + ", ".join(fehlt))
        vid = body.get("vorgang_id")
        if vid is not None and int(vid) not in self._vorgaenge:
            raise Fehler(f"Vorgang {vid} gibt es nicht", 404)
        vid = int(vid) if vid is not None else None
        text = body.get("text") or ("Scan" if body.get("scan") else "Kalender" if body.get("kalender")
                                    else body["quelle"])
        z = self._zeile("EINGANG", f"{body['absender']}: {text}", vid)
        return ({"ok": True, "beispiel": True, "zeilen": [z], "vorgang_ids": [vid] if vid else []},
                [{"art": "protokoll", "vorgang_id": vid, "nr": z["nr"]}])

    def fakt(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        fehlt = [k for k in ("vorgang_id", "fakt", "wert", "rolle", "absender") if body.get(k) in (None, "")]
        if fehlt:
            raise Fehler("Felder fehlen: " + ", ".join(fehlt))
        v = self.vorgang(int(body["vorgang_id"]))
        tb = v.setdefault("tagebuch", [])
        eintrag = {"nr": len(tb) + 1, "zeit": body.get("gilt_ab") or self._jetzt.isoformat(), "rolle": body["rolle"],
                   "absender": body["absender"], "fakt": body["fakt"], "wert": str(body["wert"]),
                   "bezug": body.get("bezug") or "", "wirkung": "uebernommen"}
        tb.append(eintrag)
        z = self._zeile("FAKT", f"{body['fakt']} = {body['wert']} ({body['absender']})", v["id"])
        return ({"ok": True, "eintrag": eintrag, "zeilen": [z]},
                [{"art": "vorgang", "vorgang_id": v["id"]}, {"art": "protokoll", "vorgang_id": v["id"], "nr": z["nr"]}])

    def uhr(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if body.get("auf"):
            try:
                neu = datetime.fromisoformat(str(body["auf"]))
            except ValueError as e:
                raise Fehler(f"auf ist keine ISO-Zeit: {e}") from e
            self._jetzt = neu if neu.tzinfo else neu.replace(tzinfo=self._jetzt.tzinfo)
        elif body.get("plus_minuten") is not None:
            self._jetzt += timedelta(minutes=float(body["plus_minuten"]))
        else:
            raise Fehler("plus_minuten oder auf angeben")
        jetzt = self._jetzt.isoformat()
        return {"ok": True, "jetzt": jetzt, "zeilen": []}, [{"art": "uhr", "vorgang_id": None, "jetzt": jetzt}]

    def zuruecksetzen(self, body: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        self._jetzt = datetime.fromisoformat(START)
        self._laden()
        return ({"ok": True, "jetzt": self._jetzt.isoformat()},
                [{"art": "vorgang", "vorgang_id": vid} for vid in self._vorgaenge])
