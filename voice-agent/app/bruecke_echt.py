"""Echtmodus der Brücke: die Ticket-Pipeline (backend/, Paket `pipeline`) am Voice-Server. Owner: Session 2.

Vertrag: backend/docs/INTEGRATION.md §2 (Hinweg, Rückweg, Tool-Ergebnis) und §5 (JSON). Eine Pipeline je Prozess.

* Hinweg: `melden(ctx, verstanden, text)` liefert ein vorverstandenes Signal ein (Quelle `voice`, Rolle `gast`,
  Reservierung und Wohnung aus dem CallContext). Kein Gemini-Aufruf im Gespräch: gebaut wird mit `KeineKI` und
  `stufe2=False`.
* Rückweg: nach jedem Aufruf spiegelt `Spiegel` Vorgänge und Tickets in den Fall-Speicher (app.cases.store, Vertrag
  unverändert): Vorgang -> Fall, Ticket -> Aktion (einmal anlegen, danach nur ändern). Zurückgezogene Tickets bleiben
  als `failed` mit Grund sichtbar.
* Eine Uhr: vor jedem Aufruf wird die Pipeline auf die Voice-Uhr (app.sim.clock) vorgespult; sie läuft nie zurück.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import re
import threading
from datetime import datetime
from typing import Any, Callable

from app import bruecke_json as bj
from app.bruecke_beispiel import Fehler
from app.cases import store as cases
from app.context import CallContext
from app.sim import clock

log = logging.getLogger(__name__)

# Rückweg (INTEGRATION.md §2.2)
PRIORITAET = {"dringend": "urgent", "hoch": "high", "mittel": "medium", "niedrig": "low"}
STATUS = {"offen": "planned", "wartet_freigabe": "planned", "wartet_beruhigung": "planned", "blockiert": "planned",
          "ausgefuehrt": "done", "erledigt": "confirmed", "zurueckgezogen": "failed", "gescheitert": "failed"}
JOB = {"auftrag", "termin", "frage", "lageranfrage", "rueckgabe", "teilkauf", "kauf"}
SMS = {"nachricht", "angebot", "zahlungslink"}
FREIGABE = {"erstattung", "entschaedigung", "hotel", "kredit", "storno_kulanz"}

WEG_NAME = {"storno": "storno_angebot"}  # Pipeline -> Vertrag §5
WEG_SATZ = {"reparatur_jetzt": "repair today", "reparatur_spaeter": "repair is planned",
            "umzug": "a move to another free flat is offered", "storno_angebot": "an early check-out with refund is offered",
            "entschaedigen": "the guest's own costs are reviewed for a refund", "extern": "the cause is outside the flat "
            "(building or provider); we follow up"}
TITEL = {"dusche_defekt": "Dusche defekt", "kein_warmwasser": "Kein Warmwasser", "keine_heizung": "Heizung aus",
         "kein_strom": "Kein Strom", "kein_wc": "WC defekt", "kein_zugang": "Kein Zugang",
         "therme_stoerung": "Therme gestört", "kein_internet": "Kein Internet", "geraet_defekt": "Gerät defekt",
         "abfluss_verstopft": "Abfluss verstopft", "gasgeruch": "Gasgeruch", "wasserschaden": "Wasserschaden",
         "schaden": "Schaden", "schimmel": "Schimmel", "unsauber": "Nicht sauber", "fehlt": "Etwas fehlt",
         "rauchmelder": "Rauchmelder piept", "schloss_akku": "Batterie des Türschlosses leer",
         "zugang_fehlgeschlagen": "Zugang fehlgeschlagen", "schaedlinge": "Schädlinge", "laerm": "Lärm"}
FALLART_TITEL = {"entschaedigung": "Entschädigung", "wunsch": "Wunsch des Gastes", "zusage": "Zusagen an den Gast",
                 "checkzeiten": "Check-in/Check-out-Zeit", "verlaengerung": "Verlängerung", "runde": "Runde",
                 "zahlung": "Zahlung", "information": "Information", "wissenskonflikt": "Wissenskonflikt",
                 "hausregel": "Hausregel", "anreise_gefaehrdet": "Anreise gefährdet", "ursache": "Ursache klären"}
UNSPEZIFISCH = {None, "", "geraet_defekt", "sonstiges", "schaden", "fehlt"}  # dann Titel aus dem Gespräch
_GEHEIM = re.compile(r"\{geheim:[^}]*\}")


def _iso(t: Any) -> str | None:
    """ISO-Zeit auf Sekunden (die Voice-Uhr läuft in Echtzeit, Mikrosekunden stören nur in der Anzeige)."""
    if not t:
        return None
    return t.replace(microsecond=0).isoformat() if isinstance(t, datetime) else t.isoformat()


def _sauber(text: str | None) -> str | None:
    """Platzhalter für Codes nie nach außen (die Codes selbst stehen ohnehin nie in der Pipeline)."""
    return _GEHEIM.sub("[per SMS]", text) if text else text


# ---------------------------------------------------------------------------------------------------- Pipeline bauen

def vorlauf_an() -> bool:
    """PIPELINE_VORLAUF=an: beim Bauen den kompletten 10:00-Paketstand (S01–S14 + Vorlauf + Wächter) einspielen."""
    return os.environ.get("PIPELINE_VORLAUF", "aus").strip().lower() in ("an", "on", "1", "true", "ja", "paket", "voll", "nur_vorlauf")


def paket_stand_einspielen(p: Any) -> int:
    """Spielt den 10:00-Schnappschuss aller 14 Arbio-Situationen (S01–S14) inkl. Vorlauf, Mails & Wächter ein.

    Nutzt die vorverstandenen Vor-10:00-Schritte aus `backend/szenarien/paket/tag.json` (ohne Gemini-Aufrufe,
    damit der Server sofort startet und alle Situationen S01–S14 direkt in Pipeline, Abteilungen und Freigaben stehen).
    """
    from pipeline import szenario as sz_mod  # noqa: PLC0415

    tag = sz_mod.laden("paket/tag")
    grenze = str(tag.get("start") or "2026-11-28T10:00")
    anzahl = 0
    for schritt in tag.get("schritte") or []:
        if "pruefe" in schritt:
            continue
        zeit = schritt.get("zeit")
        ist_stand = (
            bool(schritt.get("vorlauf"))
            or "verlauf" in schritt
            or (isinstance(zeit, str) and zeit <= grenze)
            or schritt.get("herkunft") == "s13#4"
        )
        if not ist_stand:
            continue
        auszufuehren = schritt
        if "mail" in schritt and isinstance(zeit, str) and zeit > grenze:
            auszufuehren = dict(schritt, zeit=grenze)
        sz_mod._ausfuehren(auszufuehren, p)
        anzahl += 1
    return anzahl


def pipeline_bauen(vorlauf: bool | None = None) -> Any:
    """Eine Pipeline auf dem Datenpaket des Voice-Agents, Start = Voice-Uhr. Wirft ImportError ohne Backend/Kern.
    Mit Vorlauf (Schalter PIPELINE_VORLAUF=an oder vorlauf=True) spielt sie den kompletten 10:00-Stand des
    Arbio-Datenpakets (Vorlauf, Wächter und alle 14 Situationen S01–S14) ein."""
    from app.config import DATA_DIR
    from pipeline import einstellungen, kern  # noqa: PLC0415  Backend ist optional
    from pipeline.ki import KeineKI

    os.environ["ARBIO_PACK_DIR"] = str(DATA_DIR)  # eine Welt: immer das Paket des Voice-Agents
    p = kern.bauen("paket", clock.now(), einstellungen=einstellungen.laden(), ki=KeineKI(), stufe2=False)
    aktiv = vorlauf_an() if vorlauf is None else vorlauf
    if aktiv:
        modus = os.environ.get("PIPELINE_VORLAUF", "an").strip().lower()
        if modus == "nur_vorlauf":
            from pipeline import vorlauf as vorlauf_modul  # noqa: PLC0415

            vorlauf_modul.vorlauf(p, text=False)
        else:
            try:
                paket_stand_einspielen(p)
            except Exception as e:  # noqa: BLE001  Rückfall auf einfachen Vorlauf, falls tag.json fehlt
                log.warning("Paket-Stand (S01–S14) konnte nicht geladen werden, nutze Vorlauf: %s", e)
                from pipeline import vorlauf as vorlauf_modul  # noqa: PLC0415

                vorlauf_modul.vorlauf(p, text=False)
    return p


# ---------------------------------------------------------------------------------------------------- Vorgang -> JSON

def _weg_name(name: str | None) -> str | None:
    return WEG_NAME.get(name, name) if name else None


def _grund(t: Any, zeilen: list[Any], weg: Any) -> str:
    """Grund eines Tickets: letzte Protokollzeile, die es nennt ('…, weil X'), sonst Detail oder Weg."""
    schluessel = t.soll.schluessel
    for z in reversed(zeilen):
        if schluessel in z.text:
            if " weil " in z.text:
                return z.text.split(" weil ", 1)[1].strip()
            if z.art in ("ZURÜCK", "GEGENZUG"):
                return z.text
            break
    return t.soll.detail("grund") or (weg.grund if weg else "")


def _ticket(t: Any, kinder: list[dict], zeilen: list[Any], v: Any, gesendet: dict[str, Any]) -> dict[str, Any]:
    s = t.soll
    fg = t.freigabe
    out = {
        "id": t.id, "abteilung": s.abteilung, "an": s.detail("an") or s.abteilung, "aktion": s.aktion,
        "ergebnis": _sauber(s.ergebnis), "frist": _iso(s.frist), "status": t.status, "arbeitsstand": t.arbeitsstand,
        "rueckbau": None if getattr(t, "rueckbau", "keiner") in ("keiner", "", None) else t.rueckbau,
        "grund": _grund(t, zeilen, v.weg), "betrag_eur": s.betrag_eur,
        "freigabe": ({"von": fg.von, "zeit": _iso(fg.zeit), "betrag_eur": fg.betrag, "umfang": fg.umfang}
                     if fg else None),
        "geaendert": t.letzte_art == "GEÄNDERT", "kinder": kinder,
        # zusätzliche Felder (Vertrag erlaubt neue Felder)
        "freigabe_bei": t.freigabe_bei, "betrag_offen": s.betrag_offen,
    }
    if s.aktion in SMS:
        out["text"] = _sauber(s.detail("text")) or None
        out["gesendet_um"] = _iso(gesendet.get(t.id))
    return out


def _baum(v: Any, zeilen: list[Any], gesendet: dict[str, Any]) -> list[dict[str, Any]]:
    tickets = list(v.tickets.values())
    kinder: dict[str | None, list[Any]] = {}
    schluessel = {t.soll.schluessel for t in tickets}
    for t in tickets:
        eltern = t.soll.eltern if t.soll.eltern in schluessel else None
        kinder.setdefault(eltern, []).append(t)

    def knoten(t: Any) -> dict[str, Any]:
        return _ticket(t, [knoten(k) for k in kinder.get(t.soll.schluessel, [])], zeilen, v, gesendet)

    return [knoten(t) for t in kinder.get(None, [])]


def _fakt_zeile(gruppe: str, x: Any) -> str:
    """Ein Eintrag des Faktenblatts als lesbare Zeile (keine Rohdaten, keine IDs)."""
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        name = x.get("name") or x.get("titel") or x.get("text") or x.get("art") or x.get("kurz") or ""
        zusatz = [str(x[k]) for k in ("status", "notiz", "zeit", "wert") if x.get(k) and str(x[k]) != str(name)]
        return f"{name}: {', '.join(zusatz)}" if zusatz else str(name)
    return f"{gruppe}: {x}"


def _faktenblatt(fb: Any) -> list[str]:
    if isinstance(fb, list):
        return [_fakt_zeile("", x) for x in fb]
    out: list[str] = []
    for k, wert in (fb or {}).items():
        if isinstance(wert, list):
            zeilen = [_fakt_zeile(k, x) for x in wert][:3]
        elif isinstance(wert, dict):
            zeilen = [_fakt_zeile(k, wert)]
        else:
            zeilen = [f"{k}: {wert}"] if wert else []
        for z in zeilen:
            z = " ".join(str(z).split())  # eine Zeile, keine Umbrüche
            if z and not z.startswith(":") and z not in out:
                out.append(z if len(z) <= 100 else z[:99] + "…")
    return [_sauber(z) for z in out[:12]]


def eingang_zuordnung(zeilen: list[Any]) -> dict[int, int]:
    """Zeilennummer -> Vorgang für `EINGANG`-Zeilen ohne Vorgang: sie gehören zum Vorgang der nächsten Zeile mit
    Vorgang (der Kern schreibt EINGANG vor dem Zuordnen). Ein neuer EINGANG ersetzt einen offenen."""
    out: dict[int, int] = {}
    offen: int | None = None
    for z in zeilen:
        if z.vorgang_id is None:
            if z.art == "EINGANG":
                offen = z.nr
        elif offen is not None:
            out[offen] = z.vorgang_id
            offen = None
    return out


def _res_der_wohnung(welt: Any, wohnung_id: str | None, tag: Any) -> str | None:
    """Reservierung, die am Tag der Eröffnung in der Wohnung wohnt (Rückfall, wenn der Vorgang keine nennt)."""
    if not wohnung_id:
        return None
    for r in getattr(welt, "reservierungen", []) or []:
        if r.wohnung_id == wohnung_id and r.aktiv and r.anreise <= tag <= r.abreise:
            return r.id
    return None


def _titel(v: Any, fallback: str | None = None) -> str:
    return (
        (TITEL.get(v.symptom or "") if v.symptom not in UNSPEZIFISCH else None)
        or (FALLART_TITEL.get(v.fallart) if not v.symptom else None)
        or fallback
        or TITEL.get(v.symptom or "", (v.symptom or v.fallart).replace("_", " ").capitalize())
    )


def vorgang_dict(v: Any, p: Any, titel: str | None = None, res_id: str | None = None) -> dict[str, Any]:
    """Ein Pipeline-Vorgang in der Form von backend/docs/api-beispiel/vorgang.json."""
    welt = p.welt
    zugeordnet = eingang_zuordnung(p.protokoll.zeilen)
    zeilen = [z for z in p.protokoll.zeilen if z.vorgang_id == v.id or zugeordnet.get(z.nr) == v.id]
    gesendet = {n["ticket"]: n.get("zeit") for msgs in getattr(p.aw, "gast_nachrichten", {}).values() for n in msgs}
    wohnung = None
    if v.wohnung_ids:
        try:
            w = welt.wohnung(v.wohnung_ids[0])
            wohnung = {"id": w.id, "name": w.name, "haus": w.haus}
        except KeyError:
            wohnung = {"id": v.wohnung_ids[0], "name": None, "haus": v.haus_id}
    elif v.haus_id:
        wohnung = {"id": None, "name": None, "haus": v.haus_id}
    d = v.dringlichkeit
    geschichte_res = v.geschichte if isinstance(v.geschichte, str) and v.geschichte.startswith("rsv-") else None
    res_id = ((d.reservierung_id if d else None) or res_id or geschichte_res
              or _res_der_wohnung(welt, v.wohnung_ids[0] if v.wohnung_ids else None, v.eroeffnet_um.date()))
    gast = None
    if res_id:
        try:
            r = welt.reservierung(res_id)
            gast = {"reservierung_id": r.id, "name": r.gast_name, "sprache": r.sprache}
        except KeyError:
            gast = {"reservierung_id": res_id, "name": None, "sprache": None}
    wege = [e.wert for e in v.tagebuch if e.fakt == "weg"]
    vorher = next((w for w in reversed(wege[:-1]) if w != (v.weg.name if v.weg else None)), None)
    weg = None
    if v.weg:
        weg = {"aktuell": _weg_name(v.weg.name), "vorher": _weg_name(vorher), "grund": v.weg.grund,
               "kostenkarte": [{"weg": _weg_name(k.name), "betrag_eur": round(sum(b for _, b in k.kosten), 2),
                                "posten": ", ".join(t for t, _ in k.kosten), "entscheider": k.entscheider,
                                "gewaehlt": k.name == v.weg.name} for k in v.karte]}
    k = v.kette
    tickets = _baum(v, zeilen, gesendet)
    abgelehnt = {id(b) for _, b in v.widersprueche}
    fb = p.finanzbuch
    return {
        "id": v.id,
        "titel": _titel(v, titel),
        "beschreibung": titel,
        "fallart": v.fallart, "objekt": getattr(v, "objekt", "wohnung"), "status": v.status,
        "stufe": getattr(v, "stufe", 0), "runde": v.runde, "wohnung": wohnung, "gast": gast,
        "dringlichkeit": ({"gast": d.gast, "reparatur": d.reparatur, "grund": _sauber(d.grund),
                           "quelle": "lage" if v.wert("lage") else "regel"} if d else None),
        "weg": weg,
        "kette": ({"gast_bis": _iso(k.gast_bis), "luecke_tage": k.luecke_tage,
                   "naechste_anreise": _iso(k.naechste_anreise), "anreise_gefaehrdet": k.gefaehrdet} if k else None),
        "faktenblatt": _faktenblatt(getattr(v, "faktenblatt", [])),
        "tickets": tickets,
        "freigaben_offen": [{"ticket_id": t["id"], "betrag_eur": t["betrag_eur"], "wofuer": t["ergebnis"],
                             "bei": t.get("freigabe_bei"), "seit": None, "grund": t["grund"]}
                            for t in bj.alle_tickets(tickets) if t["status"] == "wartet_freigabe"],
        "finanzen": {"zugesagt_eur": fb.zugesagt(v.id), "gebucht_eur": fb.gebucht(v.id),
                     "buchungen": [{"id": b.id, "zeit": _iso(b.zeit), "art": b.art, "betrag_eur": b.betrag,
                                    "ticket": b.ticket_id, "bezug": b.bezug, "grund": b.grund}
                                   for b in fb.alle() if b.vorgang_id == v.id]},
        "tagebuch": [{"nr": e.nr, "zeit": _iso(e.gemeldet_um), "rolle": e.rolle, "absender": e.absender,
                      "fakt": e.fakt, "wert": _sauber(e.wert), "bezug": e.bezug,
                      "wirkung": "widerspruch" if id(e) in abgelehnt else "uebernommen"}
                     for e in v.tagebuch if e.fakt not in ("lage", "lage_schluessel")],
        "protokoll": [p.protokoll.als_text(z) for z in zeilen],
        # zusätzlich
        "eroeffnet_um": _iso(v.eroeffnet_um), "umfang": v.umfang, "ursache": v.ursache,
    }


# ---------------------------------------------------------------------------------------------------- Rückweg

class Spiegel:
    """Vorgang -> Fall, Ticket -> Aktion im Fall-Speicher. Idempotent: legt jedes nur einmal an."""

    def __init__(self) -> None:
        self.faelle: dict[int, str] = {}                       # vorgang_id -> case_id
        self.fall_stand: dict[int, tuple] = {}                 # vorgang_id -> (priority, summary, team, status)
        self.aktionen: dict[str, tuple[str, str, str, str | None]] = {}  # ticket -> (case, action, status, result)

    def gespiegelt(self, case_id: str) -> bool:
        return case_id in self.faelle.values()

    def _fall(self, vd: dict[str, Any], ctx: CallContext | None) -> str:
        vid = vd["id"]
        if vid in self.faelle and cases.get_case(self.faelle[vid]):
            return self.faelle[vid]
        prio = PRIORITAET.get((vd.get("dringlichkeit") or {}).get("reparatur"), "medium")
        summary = self._summary(vd)
        team = self._team(vd)
        if ctx is not None:  # ein offener Fall des Anrufs, der noch keinem Vorgang gehört, wird übernommen
            for cid in ctx.case_ids:
                c = cases.get_case(cid)
                if c and c["status"] != "closed" and not self.gespiegelt(cid):
                    self.faelle[vid] = cid
                    cases.update_case(cid, priority=prio, summary=summary, team=team)
                    self.fall_stand[vid] = (prio, summary, team, vd["status"])
                    return cid
        if ctx is None:
            g = vd.get("gast") or {}
            ctx = CallContext(channel="text", language=(g.get("sprache") or "de")[:2] or "de",
                              call_id=f"pipeline-V{vid}")
            ctx.reservation_id = g.get("reservierung_id")
            ctx.unit_id = (vd.get("wohnung") or {}).get("id")
            ctx.guest_name = g.get("name")
        c = cases.create_case(ctx, vd["fallart"], prio, summary, team)
        self.faelle[vid] = c["id"]
        self.fall_stand[vid] = (prio, summary, team, vd["status"])
        return c["id"]

    @staticmethod
    def _summary(vd: dict[str, Any]) -> str:
        weg = (vd.get("weg") or {}).get("aktuell")
        return f"{vd['titel']} · Weg: {weg}" if weg else vd["titel"]

    @staticmethod
    def _team(vd: dict[str, Any]) -> str:
        """Führende Abteilung: die des ersten offenen Wurzel-Tickets, sonst die des ersten Tickets."""
        wurzeln = vd.get("tickets") or []
        offen = [t for t in wurzeln if t["status"] in bj.OFFEN]
        return (offen or wurzeln or [{"abteilung": "gaestekommunikation"}])[0]["abteilung"]

    @staticmethod
    def _aktion(t: dict[str, Any], titel: str) -> tuple[str, str, str]:
        if t["aktion"] in FREIGABE or t["status"] == "wartet_freigabe":
            kind = "approval_request"
        elif t["aktion"] in JOB:
            kind = "job"
        elif t["aktion"] in SMS:
            kind = "sms"
        else:
            kind = "note"
        target = t["abteilung"] if t["an"] in (None, "", t["abteilung"]) else f"{t['abteilung']}: {t['an']}"
        text = (t.get("text") if kind == "sms" else None) or t["ergebnis"] or t["aktion"]
        if t.get("betrag_eur"):
            text += f" · {t['betrag_eur']:.0f} €"
        if t.get("frist"):
            f = datetime.fromisoformat(t["frist"])
            text += f" (bis {f:%H:%M})" if f.date() == clock.now().date() else f" (bis {f:%d.%m. %H:%M})"
        return kind, target, f"{text} · {titel}"

    def spiegeln(self, vorgaenge: list[dict[str, Any]], ctx_fuer: Callable[[int], CallContext | None]
                 ) -> list[dict[str, Any]]:
        """Gibt die Änderungen als Ereignisse für /strom zurück."""
        ereignisse: list[dict[str, Any]] = []
        for vd in vorgaenge:
            vid = vd["id"]
            neu_fall = vid not in self.faelle
            cid = self._fall(vd, ctx_fuer(vid))
            stand = (PRIORITAET.get((vd.get("dringlichkeit") or {}).get("reparatur"), "medium"), self._summary(vd),
                     self._team(vd), vd["status"])
            if not neu_fall and stand != self.fall_stand.get(vid):
                alt = self.fall_stand.get(vid)
                if alt is None or stand[:3] != alt[:3]:
                    cases.update_case(cid, priority=stand[0], summary=stand[1], team=stand[2])
                self.fall_stand[vid] = stand
                ereignisse.append({"art": "vorgang", "vorgang_id": vid, "status": vd["status"]})
            elif neu_fall:
                ereignisse.append({"art": "vorgang", "vorgang_id": vid, "status": vd["status"]})
            for t in bj.alle_tickets(vd.get("tickets") or []):
                status = STATUS.get(t["status"], "planned")
                result = f"zurückgezogen: {t['grund']}" if t["status"] == "zurueckgezogen" else None
                bekannt = self.aktionen.get(t["id"])
                if bekannt is None:
                    kind, target, text = self._aktion(t, vd["titel"])
                    a = cases.add_action(cid, kind, target, text, status, result)
                    self.aktionen[t["id"]] = (cid, a["id"], status, result)
                    ereignisse.append({"art": "ticket", "vorgang_id": vid, "ticket_id": t["id"], "status": t["status"],
                                       "neu": True})
                elif (status, result) != bekannt[2:]:
                    cases.update_action(bekannt[0], bekannt[1], status=status, result=result)
                    self.aktionen[t["id"]] = (bekannt[0], bekannt[1], status, result)
                    ereignisse.append({"art": "ticket", "vorgang_id": vid, "ticket_id": t["id"], "status": t["status"]})
                if t["status"] == "wartet_freigabe" and (bekannt is None or bekannt[2] != status):
                    ereignisse.append({"art": "freigabe", "vorgang_id": vid, "ticket_id": t["id"]})
            if vd["status"] == "erledigt":
                c = cases.get_case(cid)
                if c and c["status"] != "closed":
                    cases.close_case(cid, fix_confirmed=True, guest_confirmed=True)
        return ereignisse


# ---------------------------------------------------------------------------------------------------- Quelle

class Echt:
    """Quelle für den Router (gleiche Methoden wie `Beispiel`) und Hinweg für die Tools."""

    modus = "echt"

    def __init__(self, p: Any = None, fabrik: Callable[[], Any] = pipeline_bauen):
        self._fabrik = fabrik
        self.lock = threading.RLock()
        self.p = p if p is not None else fabrik()
        self._neu_anfangen()
        if getattr(self.p, "vorgaenge", None):
            self.spiegel.spiegeln(self._dicts(), self.ctx.get)

    def _neu_anfangen(self) -> None:
        self.spiegel = Spiegel()
        self.titel: dict[int, str] = {}           # Vorgang -> Titel aus dem ersten Voice-Bericht
        self.res: dict[int, str] = {}             # Vorgang -> Reservierung des Anrufs
        self.ctx: dict[int, CallContext] = {}     # Vorgang -> Anruf, der ihn eröffnet hat
        self.anrufe: dict[str, list[int]] = {}    # call_id -> Vorgänge
        self._n = 0
        self._sz: dict[str, Any] | None = None    # laufendes Demo-Szenario
        self._sz_name: str | None = None          # angefragter Name (z. B. "paket/s05" neben "s05")
        self._sz_i = 0

    # ------------------------------------------------------------------ Uhr

    def jetzt(self) -> datetime:
        return self.p.uhr.jetzt()

    def _uhr_nachziehen(self) -> list[Any]:
        """Pipeline auf die Voice-Uhr vorspulen (nie zurück). Gibt die neuen Zeilen zurück."""
        jetzt = clock.now()
        if jetzt > self.p.uhr.jetzt():
            return list(self.p.vorspulen(jetzt) or [])
        return []

    # ------------------------------------------------------------------ lesen

    def _dicts(self) -> list[dict[str, Any]]:
        return [vorgang_dict(v, self.p, self.titel.get(vid), self.res.get(vid)) for vid, v in self.p.vorgaenge.items()]

    def vorgaenge(self) -> list[dict[str, Any]]:
        with self.lock:
            return [bj.listeneintrag(d) for d in self._dicts()]

    def vorgang(self, vid: int) -> dict[str, Any]:
        with self.lock:
            v = self.p.vorgaenge.get(vid)
            if v is None:
                raise Fehler(f"Vorgang {vid} gibt es nicht", 404)
            return vorgang_dict(v, self.p, self.titel.get(vid), self.res.get(vid))

    def abteilung(self, name: str) -> list[dict[str, Any]]:
        with self.lock:
            return bj.abteilung(self._dicts(), name)

    def gast(self, reservierung_id: str) -> dict[str, Any]:
        with self.lock:
            return bj.gast(self._dicts(), reservierung_id)

    def finanzen(self) -> dict[str, Any]:
        with self.lock:
            return bj.finanzen(self._dicts())

    def lager(self) -> dict[str, Any]:
        with self.lock:
            bewegungen = []
            for b in self.p.lager.bewegungen():
                m = re.match(r"V(\d+)/", b.get("ticket_id") or "")
                bewegungen.append({"zeit": _iso(b.get("zeit")), "art": b.get("art"), "teil": b.get("teil"),
                                   "menge": b.get("menge"), "ticket": b.get("ticket_id"),
                                   "vorgang_id": int(m.group(1)) if m else None})
            return {"bestand": self.p.lager.bestaende(), "bewegungen": bewegungen}

    def waechter(self) -> list[dict[str, Any]]:
        with self.lock:
            try:
                from pipeline import sichten  # noqa: PLC0415  ab Task 26 gefüllt

                funde = list(sichten.waechter_daten(self.p))
            except (ImportError, AttributeError):
                return []
            for f in funde:  # wohnung wie im Vorgang: {id, name, haus}
                w = f.get("wohnung")
                if isinstance(w, str):
                    try:
                        wo = self.p.welt.wohnung(w)
                        f["wohnung"] = {"id": wo.id, "name": wo.name, "haus": wo.haus}
                    except KeyError:
                        f["wohnung"] = {"id": w, "name": None, "haus": None}
                if f.get("text"):
                    f["text"] = _sauber(f["text"])
            return funde

    def protokoll(self, seit: int = 0) -> dict[str, Any]:
        with self.lock:
            return bj.protokoll(self._zeilen_json(self.p.protokoll.zeilen, mit_zeitpunkt=True), seit)

    # ------------------------------------------------------------------ Rückweg + Ereignisse

    def _nach(self, zeilen: list[Any]) -> list[dict[str, Any]]:
        ereignisse = self.spiegel.spiegeln(self._dicts(), self.ctx.get)
        ereignisse += [{"art": "protokoll", "vorgang_id": z["vorgang_id"], "nr": z["nr"]}
                       for z in self._zeilen_json(zeilen)]
        return ereignisse

    def _zeilen_json(self, zeilen: list[Any], mit_zeitpunkt: bool = False) -> list[dict[str, Any]]:
        zugeordnet = eingang_zuordnung(self.p.protokoll.zeilen)
        out = []
        for z in zeilen:
            d = {"nr": z.nr, "zeit": f"{z.zeit:%H:%M}", "art": z.art, "text": _sauber(z.text),
                 "vorgang_id": z.vorgang_id if z.vorgang_id is not None else zugeordnet.get(z.nr)}
            if mit_zeitpunkt:
                d["zeitpunkt"] = _iso(z.zeit)
            out.append(d)
        return out

    def spiegeln(self) -> list[dict[str, Any]]:
        with self.lock:
            return self._nach([])

    # ------------------------------------------------------------------ Hinweg (Tools)

    def melden(self, ctx: CallContext, verstanden: dict[str, Any], text: str,
               ereignisse_senden: Callable[[list[dict]], None] | None = None) -> dict[str, Any]:
        """Vorverstandenes Signal aus einem Tool einliefern, spiegeln, Ergebnis für den Agenten liefern."""
        from pipeline import eingang  # noqa: PLC0415

        objekt = verstanden.pop("_objekt", None)
        anliegen = verstanden.pop("_anliegen", None) or []
        zusagen = verstanden.pop("_zusagen", None) or []
        with self.lock:
            zeilen = self._uhr_nachziehen()
            self._n += 1
            zeit = max(clock.now(), self.p.uhr.jetzt())
            sig = eingang.nachricht(zeit, "gast", ctx.guest_name or "Gast", text, self.p.welt,
                                    wohnung=ctx.unit_id, reservierung=ctx.reservation_id,
                                    vorgang=verstanden.pop("_vorgang", None), verstanden=verstanden, quelle="voice")
            sig = dataclasses.replace(sig, id=f"voice-{ctx.call_id}-{self._n}", objekt=objekt)
            if anliegen or zusagen:  # Fassung 4 (V8): eingang.nachricht kennt sie im Dict noch nicht
                from pipeline.modell import Anliegen, Zusage  # noqa: PLC0415

                sig.vorverstanden.anliegen = [Anliegen(a["art"], a.get("gegenstand", ""), str(a.get("wert", "")))
                                              for a in anliegen]
                sig.vorverstanden.zusagen = [Zusage(z["art"], str(z.get("wert", "")), z.get("faellig"),
                                                    z.get("abteilung", "")) for z in zusagen]
            neu = list(self.p.einliefern(sig) or [])
            zeilen += neu
            vids = []
            for z in neu:
                if z.vorgang_id is not None and z.vorgang_id not in vids:
                    vids.append(z.vorgang_id)
            for vid in vids:
                self.ctx.setdefault(vid, ctx)
                if ctx.reservation_id:
                    self.res.setdefault(vid, ctx.reservation_id)
                self.titel.setdefault(vid, text.split(". ")[0][:80])
                if vid not in self.anrufe.setdefault(ctx.call_id, []):
                    self.anrufe[ctx.call_id].append(vid)
            ereignisse = self._nach(zeilen)
            if ereignisse_senden:
                ereignisse_senden(ereignisse)
            haupt = vids[0] if vids else None
            if haupt is None:
                return {"abgebildet": False}
            vd = vorgang_dict(self.p.vorgaenge[haupt], self.p, self.titel.get(haupt), self.res.get(haupt))
            offen = [t for t in bj.alle_tickets(vd["tickets"]) if t["status"] in bj.OFFEN]
            return {"abgebildet": bool(offen), "vorgang_id": haupt, "case_id": self.spiegel.faelle.get(haupt),
                    **antwort(vd)}

    def schloss_mit_wenig_akku(self, wohnung_id: str | None) -> tuple[str, int | None] | None:
        """Schloss der Wohnung mit dem niedrigsten Akkustand (für die Akku-Meldung an den Zugang-Workflow)."""
        welt = self.p.welt
        if not wohnung_id or not hasattr(welt, "schloesser_fuer"):
            return None
        mit_akku = [s for s in welt.schloesser_fuer(wohnung_id) if isinstance(s, dict) and s.get("resourceId")]
        if not mit_akku:
            return None
        bekannt = [s for s in mit_akku if s.get("batteryLevel") is not None]
        s = min(bekannt, key=lambda x: x["batteryLevel"]) if bekannt else mit_akku[-1]
        return s["resourceId"], s.get("batteryLevel")

    def vorgaenge_des_anrufs(self, call_id: str) -> list[int]:
        return list(self.anrufe.get(call_id, []))

    def vorgaenge_fuer_gast(self, reservation_id: str | None, unit_id: str | None) -> list[int]:
        """Offene Vorgänge eines Gastes oder seiner Wohnung (z. B. Chat nach früherem Telefonat)."""
        with self.lock:
            out: list[int] = []
            for vid, v in self.p.vorgaenge.items():
                if v.status == "erledigt":
                    continue
                if reservation_id and (self.res.get(vid) == reservation_id or v.geschichte == reservation_id):
                    out.append(vid)
                elif unit_id and unit_id in (v.wohnung_ids or []):
                    out.append(vid)
            return out

    def offene_vorgaenge_text(self, reservation_id: str | None, unit_id: str | None) -> list[str]:
        """Kurze Beschreibung offener Vorgänge für den System-Prompt (Folge-Chat kennt das Telefonat)."""
        vids = self.vorgaenge_fuer_gast(reservation_id, unit_id)
        with self.lock:
            out: list[str] = []
            for vid in reversed(vids):  # neueste zuerst (z. B. frischer Anruf vor älteren Paket-Fällen)
                v = self.p.vorgaenge.get(vid)
                if v is None or v.fallart in ("hinweis", "zahlung", "wissenskonflikt"):
                    continue
                titel = _titel(v, self.titel.get(vid))
                desc = self.titel.get(vid)
                extra = f' — "{desc}"' if desc and desc != titel else ""
                aktive_jobs = sum(
                    1 for t in v.tickets.values()
                    if t.soll.aktion == "auftrag" and t.status not in ("zurueckgezogen", "gescheitert", "erledigt")
                )
                obligo = self.p.finanzbuch.zugesagt(vid)
                warn = ""
                if aktive_jobs or obligo:
                    teile = []
                    if aktive_jobs:
                        teile.append(f"{aktive_jobs} active technician/job")
                    if obligo:
                        teile.append(f"{obligo:.0f} EUR committed")
                    warn = f" [{' · '.join(teile)} — MUST call confirm_resolution(self_resolved=true) to cancel if guest says it works again]"
                out.append(f"V{vid} {titel}{extra} ({v.fallart}, status {v.status}){warn}")
            return out

    def offen(self, vid: int) -> bool:
        with self.lock:
            v = self.p.vorgaenge.get(vid)
            return bool(v) and v.status != "erledigt"

    # ------------------------------------------------------------------ Router: ändern

    def _ein(self, sig: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        zeilen = self._uhr_nachziehen()
        neu = list(self.p.einliefern(sig) or [])
        zeilen += neu
        vids = sorted({z.vorgang_id for z in neu if z.vorgang_id is not None})
        for vid in vids:  # die Reservierung des Signals gehört zum Vorgang (Gast-Sicht, Wunsch Session 3)
            if getattr(sig, "reservierung_id", None):
                self.res.setdefault(vid, sig.reservierung_id)
        return {"ok": True, "zeilen": self._zeilen_json(zeilen), "vorgang_ids": vids}, self._nach(zeilen)

    def signal(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        from pipeline import eingang  # noqa: PLC0415

        fehlt = [k for k in ("quelle", "absender", "rolle") if not body.get(k)]
        if fehlt:
            raise Fehler("Felder fehlen: " + ", ".join(fehlt))
        with self.lock:
            zeit = max(clock.now(), self.p.uhr.jetzt())
            if body.get("kalender"):
                k = dict(body["kalender"])
                sig = eingang.kalender(zeit, k.pop("art", "buchung"), **k)
            elif body.get("scan"):
                raise Fehler("Scan bitte als Datei-Signal über die Konsole einliefern (noch nicht über HTTP)")
            else:
                sig = eingang.nachricht(zeit, body["rolle"], body["absender"], body.get("text") or "", self.p.welt,
                                        wohnung=body.get("wohnung_id"), reservierung=body.get("reservierung_id"),
                                        vorgang=body.get("vorgang_id"), verstanden=body.get("verstanden"),
                                        quelle=body["quelle"])
            return self._ein(sig)

    def ticket(self, aktion: str, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        tid = str(body.get("id") or "").strip()
        if not tid:
            raise Fehler("Feld id fehlt")
        absender = body.get("absender") or "Oberfläche"
        with self.lock:
            if not any(t.id == tid for v in self.p.vorgaenge.values() for t in v.tickets.values()):
                raise Fehler(f"Ticket {tid} gibt es nicht", 404)
            zeilen = self._uhr_nachziehen()
            if aktion == "erledigt":
                neu = self.p.erledigt(tid, body.get("text") or "", absender)
            elif aktion == "freigeben":
                try:
                    neu = self.p.freigeben(tid, absender, betrag=body.get("betrag_eur"))
                except TypeError:  # Kern vor Fassung 4 kennt `betrag` noch nicht
                    neu = self.p.freigeben(tid, absender)
            elif aktion == "ablehnen":
                neu = self.p.ablehnen(tid, body.get("text") or "abgelehnt", absender)
            else:
                raise Fehler(f"unbekannte Aktion {aktion}", 404)
            zeilen += list(neu or [])
            return {"ok": True, "zeilen": self._zeilen_json(zeilen)}, self._nach(zeilen)

    def fakt(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        from pipeline import eingang  # noqa: PLC0415

        fehlt = [k for k in ("vorgang_id", "fakt", "wert", "rolle", "absender") if body.get(k) in (None, "")]
        if fehlt:
            raise Fehler("Felder fehlen: " + ", ".join(fehlt))
        with self.lock:
            if int(body["vorgang_id"]) not in self.p.vorgaenge:
                raise Fehler(f"Vorgang {body['vorgang_id']} gibt es nicht", 404)
            zeit = max(clock.now(), self.p.uhr.jetzt())
            sig = eingang.fakt(zeit, int(body["vorgang_id"]), body["fakt"], str(body["wert"]), body["rolle"],
                               body["absender"], body.get("bezug") or "", body.get("gilt_ab"))
            return self._ein(sig)

    def uhr(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        with self.lock:
            if body.get("auf"):
                try:
                    ziel = datetime.fromisoformat(str(body["auf"]))
                except ValueError as e:
                    raise Fehler(f"auf ist keine ISO-Zeit: {e}") from e
                if ziel.tzinfo is None:
                    ziel = ziel.replace(tzinfo=clock.TZ)
            elif body.get("plus_minuten") is not None:
                from datetime import timedelta  # noqa: PLC0415

                ziel = max(clock.now(), self.p.uhr.jetzt()) + timedelta(minutes=float(body["plus_minuten"]))
            else:
                raise Fehler("plus_minuten oder auf angeben")
            if ziel < self.p.uhr.jetzt():
                raise Fehler("Die Uhr läuft nicht zurück")
            clock.start_at(ziel)  # eine Uhr: erst die Voice-Uhr, dann die Pipeline
            zeilen = list(self.p.vorspulen(ziel) or [])
            jetzt = _iso(self.p.uhr.jetzt())
            return ({"ok": True, "jetzt": jetzt, "zeilen": self._zeilen_json(zeilen)},
                    self._nach(zeilen) + [{"art": "uhr", "vorgang_id": None, "jetzt": jetzt}])

    def zuruecksetzen(self, body: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Demo auf Start. `{"vorlauf": true}` lässt danach den Vorlauf laufen (Wächter-Funde, §6.6)."""
        from app.config import settings  # noqa: PLC0415  SIM_NOW wie beim Serverstart

        body = body or {}
        with self.lock:
            clock.start_at(settings.sim_now)
            if "vorlauf" in body and self._fabrik is pipeline_bauen:
                self.p = pipeline_bauen(vorlauf=bool(body["vorlauf"]))
            else:
                self.p = self._fabrik()
            self._neu_anfangen()
            cases.reset(transcripts=False)
            ereignisse = self._nach([])  # Vorgänge aus dem Vorlauf gleich spiegeln
            jetzt = _iso(self.p.uhr.jetzt())
            return {"ok": True, "jetzt": jetzt, "vorgaenge": len(self.p.vorgaenge)}, ereignisse + [
                {"art": "vorgang", "vorgang_id": None},
                                                  {"art": "uhr", "vorgang_id": None, "jetzt": jetzt}]

    # ------------------------------------------------------------------ Demo-Szenario (Wunsch Session 3)

    @staticmethod
    def _schritt_text(s: dict[str, Any] | None) -> str | None:
        if s is None:
            return None
        if s.get("titel") or s.get("text"):
            return s.get("titel") or s.get("text")
        if s.get("vorlauf"):
            return "Vorlauf: Daten einlesen, Wächter prüfen"
        if "pruefe" in s:
            return f"Prüfpunkt {(s['pruefe'] or {}).get('id', '')}".strip()
        for k in ("scan", "kalender", "erledigt", "freigeben", "ablehnen", "transkript", "mail", "paket", "verlauf"):
            if k in s:
                return f"{k}: {s[k]}" if isinstance(s[k], str) else k
        return "Uhr läuft weiter" if s.get("uhr") else "Schritt"

    def szenario_status(self) -> dict[str, Any]:
        from pathlib import Path  # noqa: PLC0415

        from pipeline import szenario as sz_mod  # noqa: PLC0415

        with self.lock:
            ordner = Path(sz_mod.__file__).resolve().parent.parent / "szenarien"
            # auch Unterordner (Paket-Szenarien von Session 1: "paket/s05"); Name = Pfad ohne .json
            verfuegbar = sorted(f.relative_to(ordner).with_suffix("").as_posix() for f in ordner.rglob("*.json"))
            sz = self._sz
            if sz is None:
                return {"name": None, "schritt": 0, "gesamt": 0, "naechster": None, "verfuegbar": verfuegbar}
            schritte = sz.get("schritte") or []
            naechster = schritte[self._sz_i] if self._sz_i < len(schritte) else None
            return {"name": sz.get("name"), "schritt": self._sz_i, "gesamt": len(schritte),
                    "naechster": self._schritt_text(naechster), "verfuegbar": verfuegbar}

    def szenario(self, body: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """{name, schritt: true, neu?: true, welt?: "paket"|"mini"}: Szenario (neu) laden, nächsten Schritt spielen."""
        from pipeline import eingang  # noqa: PLC0415
        from pipeline import szenario as sz_mod  # noqa: PLC0415
        from pipeline.ki import KeineKI  # noqa: PLC0415

        name = body.get("name") or (self._sz or {}).get("name")
        if not name:
            raise Fehler("Feld name fehlt")
        with self.lock:
            zeilen: list[Any] = []
            ereignisse: list[dict[str, Any]] = []
            geladen = (self._sz is not None and not body.get("neu")
                       and name in (self._sz.get("name"), self._sz_name))
            if not geladen:
                try:
                    sz = sz_mod.laden(name)
                except (OSError, KeyError, ValueError) as e:
                    raise Fehler(f"Szenario {name} gibt es nicht", 404) from e
                start = eingang._zeit(sz["start"])
                clock.start_at(start)
                self.p = sz_mod.pipeline_fuer(sz, body.get("welt") or "paket", ki=KeineKI())
                vorbereiten = getattr(sz_mod, "_vergessen_behalten", None)  # wie szenario.abspielen
                if vorbereiten is not None:
                    vorbereiten(self.p)
                if not hasattr(self.p, "pruefpunkte"):
                    self.p.pruefpunkte = {}
                self._neu_anfangen()
                cases.reset(transcripts=False)
                self._sz, self._sz_name, self._sz_i = sz, name, 0
                ereignisse.append({"art": "vorgang", "vorgang_id": None})
            if body.get("schritt"):
                schritte = self._sz.get("schritte") or []
                if self._sz_i >= len(schritte):
                    raise Fehler("Szenario ist zu Ende")
                schritt = schritte[self._sz_i]
                nr = self._sz_i + 1
                n0 = len(self.p.protokoll.zeilen)
                # genau wie szenario.abspielen: Zeit darf fehlen (Vorlauf, Prüfpunkt, Verlauf mit Zeit aus den
                # Daten), Bedingungen `wenn`/`wenn_nicht` können den Schritt überspringen
                zeit_von = getattr(sz_mod, "schritt_zeit", None)
                ziel = (zeit_von(schritt, self.p.welt) if zeit_von is not None
                        else eingang._zeit(schritt["zeit"]) if schritt.get("zeit") else None)
                if ziel is not None:
                    if ziel > clock.now():
                        clock.start_at(ziel)
                    self.p.vorspulen(ziel)
                bedingung = getattr(sz_mod, "_bedingung", None)
                erfuellt, grund = bedingung(schritt, self.p) if bedingung is not None else (True, "")
                if not erfuellt:
                    schluessel = getattr(sz_mod, "schritt_schluessel", lambda s, n: f"Schritt {n}")(schritt, nr)
                    self.p.protokoll.schreiben("SZENARIO", f"{schluessel} übersprungen: {grund}")
                else:
                    if schritt.get("annahme"):
                        self.p.protokoll.schreiben("SZENARIO", "Annahme: " + (schritt.get("titel") or schritt.get("text")
                                                                              or "Schritt"))
                    sz_mod._ausfuehren(schritt, self.p)
                self._sz_i += 1
                zeilen = self.p.protokoll.zeilen[n0:]
                ereignisse += self._nach(zeilen)
            jetzt = _iso(self.p.uhr.jetzt())
            ereignisse.append({"art": "uhr", "vorgang_id": None, "jetzt": jetzt})
            status = self.szenario_status()
            return {"ok": True, **status, "jetzt": jetzt, "zeilen": self._zeilen_json(zeilen)}, ereignisse


# ---------------------------------------------------------------------------------------------------- Tool-Ergebnis

def antwort(vd: dict[str, Any]) -> dict[str, Any]:
    """Was der Agent dem Gast sagt (INTEGRATION.md §2.3): Weg, nächster Schritt, Uhrzeit. Nie: Fall/Auftrag/Ticket."""
    weg = (vd.get("weg") or {}).get("aktuell")
    tickets = list(bj.alle_tickets(vd.get("tickets") or []))
    nachrichten = [t for t in tickets if t["aktion"] in SMS and t["status"] != "zurueckgezogen"]
    schritt = (nachrichten[-1].get("text") or nachrichten[-1]["ergebnis"]) if nachrichten else None
    fristen = sorted(t["frist"] for t in tickets
                     if t.get("frist") and t["status"] in bj.OFFEN and t["aktion"] in JOB)
    bis = None
    if fristen:
        f = datetime.fromisoformat(fristen[0])
        bis = f"{f:%H:%M}" if f.date() == clock.now().date() else f"{f:%d.%m. %H:%M}"
    plan = WEG_SATZ.get(weg or "", "a colleague takes care of it")
    say = f"Tell the guest in their language what happens next: {plan}"
    if bis:
        say += f", follow-up by {bis}"
    say += ". Do not mention internal cases, tickets or jobs."
    return {"plan": {"weg": weg, "naechster_schritt": schritt, "bis": bis}, "say": say}
