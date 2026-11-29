"""Sichten (Spec §12, §32): Baumansicht und Perspektiven als Text, dazu dieselben Daten als
JSON-fertige Dicts für die HTTP-Schnittstelle (Vertrag INTEGRATION.md §5, Form wie
`docs/api-beispiel/vorgang.json`, Feldformen aus `docs/OFFEN.md` „Feldformen, die §5 offen lässt“).

Reine Funktionen: lesen die Pipeline, ändern nichts. Kein Code im Klartext: Platzhalter
`{geheim:…}` werden zu `[geheim]`, Freitext von außen läuft durch `zahlenschutz`.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from pipeline.protokoll import zahlenschutz

# ---------------------------------------------------------------------------------- Namen

WEG_NAMEN = {
    "extern": "Extern", "reparatur_spaeter": "Reparatur später", "umzug": "Umzug",
    "reparatur_jetzt": "Reparatur jetzt", "storno": "Storno-Angebot", "entschaedigen": "Entschädigen",
}
ENTSCHEIDER_NAMEN = {
    "objektbetreuung": "Objektbetreuung", "zentrale_planung": "Zentrale Planung",
    "gaesteservice": "Guest Experience",
}
# Pipeline → Vertrag §5 (`weg.entscheider`, `kostenkarte[].entscheider`): Rollen wie vorgang.json.
ENTSCHEIDER_JSON = {"objektbetreuung": "lead_objektbetreuung", "gaesteservice": "lead_gaesteservice"}
# Pipeline → Vertrag §5 (`weg.aktuell` ∈ … storno_angebot …).
WEG_JSON = {"storno": "storno_angebot"}

ZEICHEN = {
    "NEU": "+", "NACHRICHT": "+", "BUCHUNG": "+", "LAGER": "+",
    "GEÄNDERT": "~",
    "ZURÜCK": "-", "GEGENZUG": "-",
    "ERLEDIGT": "✓",
    "FREIGABE": "!", "WARTET": "!", "BLOCKER": "!",
}

TITEL = {
    "dusche_defekt": "Dusche defekt", "kein_warmwasser": "Kein Warmwasser", "keine_heizung": "Heizung aus",
    "kein_strom": "Kein Strom", "kein_wc": "WC defekt", "kein_zugang": "Kein Zugang",
    "therme_stoerung": "Therme gestört", "kein_internet": "Kein Internet", "geraet_defekt": "Gerät defekt",
    "abfluss_verstopft": "Abfluss verstopft", "gasgeruch": "Gasgeruch", "wasserschaden": "Wasserschaden",
    "schaden": "Schaden", "schimmel": "Schimmel", "unsauber": "Nicht sauber", "fehlt": "Etwas fehlt",
    "rauchmelder": "Rauchmelder piept", "schloss_akku": "Batterie des Türschlosses leer",
    "zugang_fehlgeschlagen": "Zugang fehlgeschlagen", "schaedlinge": "Schädlinge", "laerm": "Lärm",
}

# Was der Gast als nächsten Schritt liest (keine Abteilungen, keine Beträge).
GAST_SCHRITT = {
    "reparatur_jetzt": "Ein Handwerker kommt so schnell wie möglich.",
    "reparatur_spaeter": "Die Reparatur ist geplant.",
    "umzug": "Wir bieten Ihnen eine gleichwertige andere Wohnung an.",
    "storno": "Wir bieten Ihnen eine vorzeitige Abreise mit Erstattung an.",
    "entschaedigen": "Wir prüfen die Erstattung Ihrer Auslagen.",
    "extern": "Die Ursache liegt außerhalb der Wohnung; wir bleiben dran und melden uns.",
}

# Pipeline → Vertrag §5 (`rueckbau` ∈ null, laeuft, wartet_auf_rueckgabe, fertig, gescheitert).
RUECKBAU_JSON = {"keiner": None, "": None, None: None, "erledigt": "fertig"}

# Ticket-Status, die noch Arbeit bedeuten.
OFFEN = {"offen", "wartet_freigabe", "wartet_beruhigung", "ausgefuehrt", "blockiert"}

_GEHEIM = re.compile(r"\{geheim:[^}]*\}|\[geheim:[^\]]*\]")

def sauber(text: str | None) -> str | None:
    """Platzhalter und Ziffernfolgen (Codes) nie im Klartext. Nur vollständige Datumsangaben
    bleiben stehen (geheim.schutz); allein stehende Jahreszahlen werden maskiert (Sicherheit vor
    Lesbarkeit: „Code ist 2019“ darf nicht durchrutschen)."""
    if not text:
        return text
    return zahlenschutz(_GEHEIM.sub("[geheim]", str(text)))


def _platzhalter(text: str | None) -> str | None:
    """Nur Platzhalter ersetzen (für Texte, die die Pipeline selbst schreibt: Beträge bleiben)."""
    return _GEHEIM.sub("[geheim]", text) if text else text


def _iso(t: datetime | date | None) -> str | None:
    return t.isoformat() if t else None


def _eur(betrag: float) -> str:
    return f"{betrag:.0f} €"


def _weg_name(name: str | None) -> str:
    return WEG_NAMEN.get(name or "", (name or "").replace("_", " ").capitalize())


def _entscheider(name: str | None) -> str:
    return ENTSCHEIDER_NAMEN.get(name or "", (name or "").replace("_", " ").capitalize())


def entscheider_json(name: str | None) -> str | None:
    """Entscheider als Rolle für die JSON-Sichten (`objektbetreuung` → `lead_objektbetreuung`)."""
    return ENTSCHEIDER_JSON.get(name, name) if name else name


def _kosten(weg) -> str:
    return " · ".join(f"{text} {_eur(b)}" for text, b in weg.kosten)


def _wohnungsname(welt, wohnung_id: str) -> str:
    try:
        return welt.wohnung(wohnung_id).name
    except KeyError:
        return wohnung_id


def _res_ids(welt) -> set[str]:
    return {r.id for r in getattr(welt, "reservierungen", [])}


def _kuerzen(schluessel: str, res_ids: set[str]) -> str:
    """Reservierungs-IDs in Schlüsseln auf 8 Zeichen plus `…` (auch vor `#`, auch bei Nachträgen)."""
    teile = []
    for seg in schluessel.split("/"):
        kopf, raute, rest = seg.partition("#")
        if kopf in res_ids:
            kopf = kopf[:8] + "…"
        teile.append(kopf + raute + rest)
    return "/".join(teile)


# ---------------------------------------------------------------------------------- Baum (Text)

def _status_text(t) -> str:
    s = t.status
    if s == "offen":
        return "wartet auf Eltern" if t.soll.eltern else "offen"
    if s == "wartet_freigabe":
        return f"wartet auf Freigabe ({t.freigabe_bei or '?'})"
    if s == "wartet_beruhigung":
        return f"Beruhigung bis {t.wartet_bis:%H:%M}" if t.wartet_bis else "Beruhigung"
    if s == "ausgefuehrt":
        return "ausgeführt"
    if s == "zurueckgezogen":
        return "zurückgezogen"
    return s


def _frist_text(frist: datetime | None, tag: date) -> str:
    if frist is None:
        return ""
    return f"bis {frist:%H:%M}" if frist.date() == tag else f"bis {frist:%d.%m. %H:%M}"


def _betrag_text(soll) -> str:
    if soll.betrag_offen:
        return "offen"
    if soll.betrag_eur is None:
        return ""
    return _eur(soll.betrag_eur)


def _kinder(v) -> dict[str | None, list]:
    """Eltern-Schlüssel → Kinder in der Reihenfolge des Anlegens; Wurzeln unter `None`."""
    kinder: dict[str | None, list] = {}
    for key, t in v.tickets.items():
        eltern = t.soll.eltern if t.soll.eltern in v.tickets and t.soll.eltern != key else None
        kinder.setdefault(eltern, []).append(key)
    return kinder


def _kopf(v, welt, fruehere: int) -> list[str]:
    art = v.fallart
    zusatz = [x for x in (v.symptom, v.objekt if v.objekt and v.objekt != "wohnung" else None) if x]
    if zusatz:
        art += f" ({', '.join(zusatz)})"
    ort = ", ".join(_wohnungsname(welt, w) for w in v.wohnung_ids) or (v.haus_id or "–")
    zeilen = [f"Vorgang V{v.id} · {art} · {ort} · {v.status} · Runde {v.runde}"]
    d = v.dringlichkeit
    if d is not None:
        zeilen.append(f"Reparatur: {d.reparatur.upper()} · Gast: {d.gast}")
        grund = d.grund.split("weil: ", 1)[1] if "weil: " in d.grund else d.grund
        zeilen.append(f"weil: {_platzhalter(grund)}")
    weg = v.weg or (v.karte[0] if v.karte else None)
    if weg is not None:
        teile = [f"Weg: {_weg_name(weg.name)}", f"entscheidet {_entscheider(weg.entscheider)}"]
        if weg.kosten:
            teile.append(_kosten(weg))
        zeilen.append(" · ".join(teile))
        andere = [k for k in v.karte if k.name != weg.name]
        if andere:
            texte = []
            for k in andere:
                kosten = ", ".join(f"{text} {_eur(b)}" for text, b in k.kosten)
                texte.append(f"{_weg_name(k.name)} ({kosten})" if kosten else _weg_name(k.name))
            zeilen.append("     sonst möglich: " + ", ".join(texte))
    k = v.kette
    if k is not None:
        teile = []
        if k.gast_bis:
            teile.append(f"Gast bis {k.gast_bis:%d.%m.}")
        if k.luecke_tage is not None:
            teile.append(f"Lücke {k.luecke_tage} Tage")
        teile.append(f"nächste Anreise {k.naechste_anreise:%d.%m.}" if k.naechste_anreise
                     else "keine nächste Anreise")
        text = "Kette: " + " · ".join(teile)
        if k.gefaehrdet:
            if k.reparatur_fruehestens:
                text += f" · Reparatur frühestens {k.reparatur_fruehestens:%d.%m.}"
            text += " · ANREISE GEFÄHRDET"
        zeilen.append(text)
    if not fruehere:
        fruehere = _zahl(v.wert("fruehere_meldungen"))
    if fruehere:
        zeilen.append(f"Hinweis: {fruehere} frühere Meldungen in dieser Wohnung")
    zeilen += _kopf_f4(v, welt)
    return zeilen


# Fassung 4 (Spec §17.3, §17.8, §17.10, §30): zusätzliche Kopfzeilen, alle NACH den bisherigen.

STUFEN_NAMEN = {0: "noch nichts behoben", 1: "Symptom beendet", 2: "Funktion wiederhergestellt",
                3: "Nachweis liegt vor", 4: "Gast informiert", 5: "Gast bestätigt"}
TRAEGER_NAMEN = {"arbio": "Arbio", "eigentuemer": "Eigentümer", "gast": "Gast", "plattform": "Plattform",
                 "hausverwaltung": "Hausverwaltung"}
RUECKBAU_NAMEN = {"laeuft": "läuft", "gescheitert": "gescheitert", "erledigt": "erledigt"}


def _zahl(wert) -> int:
    try:
        return int(wert)
    except (TypeError, ValueError):
        return 0


def _traeger_text(weg) -> str:
    """`Weg: Posten 450 € → Arbio · …` aus `weg.kosten_traeger` (leer, solange keine Träger gesetzt sind)."""
    traeger = dict(getattr(weg, "kosten_traeger", ()) or ())
    teile = [f"{text} {_eur(b)} → {TRAEGER_NAMEN.get(traeger[text], traeger[text])}"
             for text, b in weg.kosten if text in traeger]
    return f"{_weg_name(weg.name)}: " + " · ".join(teile) if teile else ""


def _datum_kurz(iso) -> str:
    try:
        return f"{datetime.fromisoformat(str(iso)):%d.%m.}"
    except ValueError:
        return str(iso)


def _uhr_kurz(iso) -> str:
    try:
        return f"{datetime.fromisoformat(str(iso)):%d.%m. %H:%M}"
    except ValueError:
        return str(iso or "?")


def faktenblatt_zeilen(fb) -> list[str]:
    """Das Faktenblatt (Spec §17.3) gekürzt auf drei Zeilen; leer, wenn es nichts enthält."""
    if not isinstance(fb, dict) or not any(fb.values()):
        return []
    ausstattung = fb.get("ausstattung") or []
    kaputt = [a["name"] for a in ausstattung if a.get("status") not in (None, "", "operational")]
    wissen_ = fb.get("wissen") or []
    gesperrt = sum(1 for w in wissen_ if w.get("gesperrt") or not w.get("ki_erlaubt", True))
    offen = sum(1 for a in fb.get("auftraege") or [] if a.get("offen"))
    eins = (f"Faktenblatt: Ausstattung {len(ausstattung)}"
            + (f" (außer Betrieb: {', '.join(kaputt)})" if kaputt else "")
            + f" · Aufträge offen {offen} · Wissen {len(wissen_)}"
            + (f" ({gesperrt} nicht für die KI)" if gesperrt else ""))
    gespraech = fb.get("gespraech") or []
    teile = [f"Gespräch {len(gespraech)} Nachrichten"
             + (f", zuletzt {_uhr_kurz(gespraech[-1].get('zeit'))} ({gespraech[-1].get('rolle')})"
                if gespraech else "")]
    for s in fb.get("schloesser") or []:
        akku = s.get("akku")
        teile.append((f"Schloss {akku} %" if akku is not None else "Schloss")
                     + (f" {s['status']}" if s.get("status") else ""))
    if fb.get("mails"):
        teile.append(f"Mails {len(fb['mails'])}")
    zwei = "     " + " · ".join(teile)
    belegung = next(iter((fb.get("belegung") or {}).values()), {}) or {}
    drei_teile = ["anwesend " + str(belegung["anwesend"])[:8] + "…" if belegung.get("anwesend")
                  else "niemand anwesend"]
    anreisen = belegung.get("anreisen") or []
    drei_teile.append(f"nächste Anreise {_datum_kurz(anreisen[0]['anreise'])}" if anreisen
                      else "keine nächste Anreise")
    z = fb.get("zustaendige") or {}
    if z.get("dienstleister"):
        drei_teile.append(f"Zuständig {z['dienstleister']}"
                          + ("" if z.get("erreichbar") is None
                             else " (erreichbar)" if z["erreichbar"] else " (nicht erreichbar)"))
    drei = "     " + " · ".join(drei_teile)
    return [sauber(x) for x in (eins, zwei, drei)]


def _kopf_f4(v, welt) -> list[str]:
    zeilen = [f"Objekt: {v.objekt or 'wohnung'}"]
    if v.geschichte:
        zeilen.append(f"Gastgeschichte: {_kuerzen(v.geschichte, _res_ids(welt))}")
    s = stufe_von(v)
    zeilen.append(f"Stufe: {s} von 5 ({STUFEN_NAMEN.get(s, '')})")
    zeilen += faktenblatt_zeilen(v.faktenblatt)
    wege = ([v.weg] if v.weg else []) + [k for k in v.karte if v.weg is None or k.name != v.weg.name]
    texte = [t for t in (_traeger_text(w) for w in wege) if t]
    if texte:
        zeilen.append("Kostenträger: " + " | ".join(texte))
    for key, t in v.tickets.items():
        if t.rueckbau in RUECKBAU_NAMEN:
            # ohne `#<Runde>`, damit Suchen nach der Ticket-Zeile im Baum nicht den Kopf treffen
            zeilen.append(f"Rückbau: {_kuerzen(key.split('#')[0], _res_ids(welt))} {RUECKBAU_NAMEN[t.rueckbau]}")
    return zeilen


def baum(v, welt, seit_zeile: int = 0, fruehere: int = 0) -> str:
    """Baumansicht eines Vorgangs (Spec §12): Kopf mit Dringlichkeit, Weg, Kette; darunter die
    Tickets als Baum. Erste Spalte markiert Änderungen nach Protokollzeile `seit_zeile`."""
    zeilen = _kopf(v, welt, fruehere)
    res_ids = _res_ids(welt)
    kinder = _kinder(v)
    tag = v.eroeffnet_um.date()
    roh: list[tuple[str, str, str, str, str]] = []   # zeichen, name, status, frist, betrag

    def gehen(key: str, praefix: str, letztes: bool) -> None:
        t = v.tickets[key]
        zeichen = ZEICHEN.get(t.letzte_art, " ") if t.letzte_zeile > seit_zeile else " "
        name = praefix + ("└─ " if letztes else "├─ ") + _kuerzen(key, res_ids)
        roh.append((zeichen, name, _status_text(t), _frist_text(t.soll.frist, tag), _betrag_text(t.soll)))
        unter = kinder.get(key, [])
        for i, k in enumerate(unter):
            gehen(k, praefix + ("   " if letztes else "│  "), i == len(unter) - 1)

    wurzeln = kinder.get(None, [])
    for i, key in enumerate(wurzeln):
        gehen(key, "", i == len(wurzeln) - 1)
    if roh:
        b_name = max(len(r[1]) for r in roh) + 2
        b_status = max(len(r[2]) for r in roh) + 2
        b_frist = max(len(r[3]) for r in roh) + 2
        b_betrag = max(len(r[4]) for r in roh)
        for zeichen, name, status, frist, betrag in roh:
            zeilen.append(f"{zeichen} {name:<{b_name}}{status:<{b_status}}{frist:<{b_frist}}"
                          f"{betrag:>{b_betrag}}".rstrip())
    else:
        zeilen.append("  (keine Tickets)")
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------------- weitere Sichten (Text)

def finanzen(finanzbuch, vorgang_id: int | None = None) -> str:
    buchungen = [b for b in finanzbuch.alle() if vorgang_id is None or b.vorgang_id == vorgang_id]
    if not buchungen:
        return "Finanzbuch: keine Buchungen"
    zeilen = ["Finanzbuch:"]
    for b in buchungen:
        betrag = f"{b.betrag:+.0f} €"
        bezug = f"zu {b.bezug}" if b.bezug else ""
        zeilen.append(f"  {b.id:<4} {b.zeit:%d.%m. %H:%M}  {b.art:<12}{betrag:>9}  {bezug:<8} {b.ticket_id}")
    for vid in sorted({b.vorgang_id for b in buchungen}):
        zeilen.append(f"  V{vid}: zugesagt {_eur(finanzbuch.zugesagt(vid))} · "
                      f"gebucht {_eur(finanzbuch.gebucht(vid))}")
    return "\n".join(zeilen)


def lager(lager_) -> str:
    zeilen = ["Lager, Bestand:"]
    for teil, n in sorted(lager_.bestaende().items()):
        zeilen.append(f"  {teil}: {n}")
    bewegungen = lager_.bewegungen()
    zeilen.append("Bewegungen:" if bewegungen else "Bewegungen: keine")
    for b in bewegungen:
        bezug = f" (zu {b['bezug']})" if b.get("bezug") else ""
        zeilen.append(f"  {b['id']:<4} {b['zeit']:%d.%m. %H:%M}  {b['art']:<12} {b['teil']} ×{b['menge']}  "
                      f"{b['ticket_id']}{bezug}")
    return "\n".join(zeilen)


def abteilung(name: str, vorgaenge) -> str:
    """Alle nicht zurückgezogenen Tickets der Abteilung über alle Vorgänge, dazu Tickets,
    die bei ihr auf Freigabe warten."""
    liste = vorgaenge.values() if isinstance(vorgaenge, dict) else vorgaenge
    eigene, freigaben = [], []
    for v in liste:
        tag = v.eroeffnet_um.date()
        for t in v.tickets.values():
            zeile = (f"  {t.id}  {_status_text(t)}  {_frist_text(t.soll.frist, tag)}  "
                     f"{_betrag_text(t.soll)}  {_platzhalter(t.soll.ergebnis)}")
            zeile = re.sub(r" {3,}", "  ", zeile).rstrip()
            if t.soll.abteilung == name and t.status != "zurueckgezogen":
                eigene.append(zeile)
            elif t.freigabe_bei == name and t.status == "wartet_freigabe":
                freigaben.append(zeile)
    zeilen = [f"Abteilung {name}:"] + (eigene or ["  (keine Tickets)"])
    if freigaben:
        zeilen += ["Wartet auf deine Freigabe:"] + freigaben
    return "\n".join(zeilen)


def gast(res_id: str, aw) -> str:
    nachrichten = getattr(aw, "gast_nachrichten", {}).get(res_id, [])
    if not nachrichten:
        return f"Gast {res_id}: keine Nachrichten"
    zeilen = [f"Nachrichten an Gast {res_id}:"]
    # Fassung 4 (§17.5): je Nachricht Version und Mitteilungsstand; ältere Versionen gelten als ersetzt.
    basis = [str(n.get("ticket") or "").split("#")[0] for n in nachrichten]
    nummer: dict[str, int] = {}
    for n, b in zip(nachrichten, basis):
        nummer[b] = nummer.get(b, 0) + 1
        letzte = nummer[b] == basis.count(b)
        version = f" v{nummer[b]}" if b and basis.count(b) > 1 else ""
        zeit = f"{n['zeit']:%d.%m. %H:%M}" if n.get("zeit") else "–"
        stand = n.get("stand") or {}
        stand_text = ("  [Stand: " + ", ".join(f"{k}={sauber(str(w))}" for k, w in sorted(stand.items())) + "]"
                      if stand else "")
        zeilen.append(f"  {zeit}{version}{'' if letzte else ' (ersetzt)'}  {sauber(n.get('text')) or '–'}{stand_text}")
    return "\n".join(zeilen)


def wohnung(wohnung_id: str, pipeline) -> str:
    p = pipeline
    zeilen = [f"Wohnung {_wohnungsname(p.welt, wohnung_id)} ({wohnung_id})"]
    vs = [v for v in p.vorgaenge.values() if wohnung_id in v.wohnung_ids]
    zeilen.append("Vorgänge:" if vs else "Vorgänge: keine")
    for v in vs:
        zeilen.append(f"  V{v.id}  {v.symptom or v.fallart}  {v.status}  Runde {v.runde}")
    heute = p.uhr.jetzt().date()
    kette = sorted((r for r in p.kalender.reservierungen()
                    if r.wohnung_id == wohnung_id and r.aktiv and r.abreise >= heute),
                   key=lambda r: r.anreise)
    zeilen.append("Buchungskette ab heute:" if kette else "Buchungskette ab heute: leer")
    for r in kette:
        zeilen.append(f"  {r.anreise:%d.%m.}–{r.abreise:%d.%m.}  {r.id}")
    folgen = [f for f in p.folgeaufgaben if f.wohnung_id == wohnung_id]
    zeilen.append("Folgeaufgaben:" if folgen else "Folgeaufgaben: keine")
    for f in folgen:
        faellig = f"fällig {f.faellig:%d.%m. %H:%M}" if f.faellig else "ohne Termin"
        zeilen.append(f"  {f.id}  {f.abteilung}  {f.text}  {faellig}  {f.status}")
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------------- Fassung 4 (Text)

def _dauer(von: datetime, bis: datetime) -> str:
    minuten = max(0, int((bis - von).total_seconds() // 60))
    if minuten >= 1440:
        return f"{minuten // 1440} Tage"
    return f"{minuten // 60} Std. {minuten % 60:02d} Min." if minuten >= 60 else f"{minuten} Min."


def waechter(p) -> str:
    """Wächter-Funde (Spec §18): Art, Wohnung, Erkennungszeit und wie lange das Problem unentdeckt war."""
    funde = waechter_daten(p)
    if not funde:
        return "Wächter: keine Funde"
    jetzt = p.uhr.jetzt()
    zeilen = ["Wächter-Funde:"]
    for f in funde:
        erkannt, seit = f.get("erkannt_um"), f.get("unentdeckt_seit")
        text = f"  {f.get('art')}  {_wohnungsname(p.welt, f['wohnung']) if f.get('wohnung') else '–'}"
        text += f"  erkannt {_uhr_kurz(erkannt)}" if erkannt else ""
        if seit:
            try:
                text += f"  unentdeckt seit {_uhr_kurz(seit)} ({_dauer(datetime.fromisoformat(str(seit)), jetzt)})"
            except (ValueError, TypeError):
                text += f"  unentdeckt seit {seit}"
        if f.get("vorgang_id"):
            text += f"  V{f['vorgang_id']}"
        if f.get("text"):
            text += f"  {sauber(f['text'])}"
        zeilen.append(text)
    return "\n".join(zeilen)


def runde(p, anlage: str | None = None) -> str:
    """Runden (Spec §31): Stopps, Mitnehm-Liste, Zuständiger und Kostenkarte; `anlage` = ID oder Name."""
    from pipeline.workflows import runde as workflow   # noqa: PLC0415  (Workflow liest nur Fakten)

    runden = [o for o in p.vorgaenge.values() if o.fallart == "runde" and o.status != "erledigt"
              and (anlage is None or anlage in (o.wert("anlage"), o.wert("anlage_name")))]
    if not runden:
        return "Runde: keine" + (f" für {anlage}" if anlage else "")
    bloecke = []
    for o in runden:
        stopps = workflow.stopps(o)
        aktiv = [s for s in stopps if s["zustand"] != "entfallen"]
        fristen = [s["frist"] for s in aktiv if s.get("frist")]
        kopf = f"Runde {o.wert('anlage_name') or o.wert('anlage')} (V{o.id}) · {len(aktiv)} Stopps"
        if o.wert("zustaendig"):
            kopf += f" · zuständig {o.wert('zustaendig')}"
        if fristen:
            kopf += f" · früheste Frist {_uhr_kurz(min(fristen))}"
        zeilen = [kopf]
        mitnehmen: list[str] = []
        for s in stopps:
            teile = [f"  [{s['zustand']}] {s.get('name') or s.get('wohnung')}: {sauber(s.get('was'))}"]
            if s.get("frist"):
                teile.append(f"bis {_uhr_kurz(s['frist'])}")
            if s.get("mitnehmen"):
                teile.append("mitnehmen " + ", ".join(s["mitnehmen"]))
                if s["zustand"] == "offen":
                    mitnehmen += [m for m in s["mitnehmen"] if m not in mitnehmen]
            zeilen.append(" · ".join(teile))
        if mitnehmen:
            zeilen.append("Mitnehmen: " + "; ".join(mitnehmen))
        weg = o.weg or (o.karte[0] if o.karte else None)
        if weg is not None and weg.kosten:
            zeilen.append(f"Kosten: {_kosten(weg)}")
        bloecke.append("\n".join(zeilen))
    return "\n\n".join(bloecke)


def faktenblatt(v) -> str:
    """Das ganze Faktenblatt eines Vorgangs als Text (Spec §17.3); leere Abschnitte entfallen."""
    fb = v.faktenblatt
    if not isinstance(fb, dict) or not any(fb.values()):
        return f"Faktenblatt V{v.id}: leer"
    abschnitte: list[tuple[str, list[str]]] = [
        ("Ausstattung", [f"{a['name']} · {a.get('status') or '–'}" + (f" · {a['notiz']}" if a.get("notiz") else "")
                         for a in fb.get("ausstattung") or []]),
        ("Aufträge", [f"{a['job']} · {a.get('art')} · {a.get('status')} · {a.get('name') or ''}".rstrip(" ·")
                      for a in fb.get("auftraege") or []]),
        ("Wissen", [f"{w['id']} · {w.get('titel')} · Revision {w.get('revision') or '–'} · "
                    f"KI {'ja' if w.get('ki_erlaubt', True) and not w.get('gesperrt') else 'nein'}"
                    for w in fb.get("wissen") or []]),
        ("Gespräch", [f"{_uhr_kurz(g.get('zeit'))} {g.get('rolle')}: {g.get('text')}"
                      for g in fb.get("gespraech") or []]),
        ("Schlösser", [f"{s.get('id')} · Akku {s.get('akku')} % · {s.get('status')} · "
                       f"zuletzt {_uhr_kurz(s.get('zuletzt'))}" for s in fb.get("schloesser") or []]),
        ("Belegung", [f"{w}: " + (f"anwesend {b['anwesend']}" if b.get("anwesend") else "niemand anwesend")
                      + "".join(f" · Anreise {_datum_kurz(a['anreise'])} ({a['res']})" for a in b.get("anreisen") or [])
                      for w, b in (fb.get("belegung") or {}).items()]),
        ("Zuständige", [f"Gewerk {z.get('gewerk')} · Dienstleister {z.get('dienstleister') or '–'}"
                        f" · Objektbetreuung {z.get('objektbetreuung') or '–'}"
                        for z in [fb.get("zustaendige") or {}] if z]),
        ("Postfach", [f"{_uhr_kurz(m.get('zeit'))} {m.get('absender')}: {m.get('betreff')}"
                      for m in fb.get("mails") or []]),
    ]
    zeilen = [f"Faktenblatt V{v.id}:"]
    for name, eintraege in abschnitte:
        if eintraege:
            zeilen += [f"  {name}:"] + [f"    {e}" for e in eintraege]
    return sauber("\n".join(zeilen))


def wissen(wohnung_id: str, p) -> str:
    """Wissenseinträge einer Wohnung (Spec §22) mit Revision und KI-Freigabe, ohne Text."""
    eintraege = p.welt.wissen_fuer(wohnung_id) if hasattr(p.welt, "wissen_fuer") else []
    zeilen = [f"Wissen zu {_wohnungsname(p.welt, wohnung_id)} ({wohnung_id}):"]
    for e in eintraege:
        try:
            e = p.aw.wissen.aktuell(e["id"])
        except (KeyError, AttributeError):
            pass
        zeilen.append(f"  {e.get('id')}  {sauber(e.get('titel'))}  Revision {e.get('revision') or '–'}  "
                      f"KI {'ja' if e.get('ki_erlaubt', True) else 'nein'}"
                      + ("  GESPERRT" if e.get("gesperrt") else ""))
    if not eintraege:
        zeilen.append("  (keine Einträge)")
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------------- Daten (JSON, §5)

def _vorgang(p, vorgang_id: int):
    v = p.vorgaenge.get(int(vorgang_id))
    if v is None:
        raise KeyError(f"Vorgang {vorgang_id} gibt es nicht")
    return v


def titel(v) -> str:
    return TITEL.get(v.symptom or "", (v.symptom or v.fallart).replace("_", " ").capitalize())


def _weg_zeilen(p, v) -> list[dict[str, Any]]:
    """WEG-Zeilen: `alt → neu: Grund · entscheidet X · Kosten`."""
    verlauf = []
    for z in p.protokoll.zeilen:
        if z.vorgang_id != v.id or z.art != "WEG":
            continue
        kopf, _, rest = z.text.partition(": ")
        von, _, nach = kopf.partition(" → ")
        teile = rest.split(" · ")
        entscheider = next((x.removeprefix("entscheidet ") for x in teile if x.startswith("entscheidet ")), None)
        verlauf.append({"zeit": _iso(z.zeit), "von": WEG_JSON.get(von, von) if von not in ("–", "") else None,
                        "nach": WEG_JSON.get(nach, nach), "grund": teile[0] if teile else "",
                        "entscheider": entscheider_json(entscheider)})
    return verlauf


def _grund(p, v, key: str, t) -> str:
    """Grund eines Tickets. Zurückgezogen: der Wegwechsel oder die Meldung, die es auslöste."""
    if t.status == "zurueckgezogen":
        zeilen = [z for z in p.protokoll.zeilen if z.vorgang_id == v.id]
        rueck = next((z for z in reversed(zeilen) if z.art in ("ZURÜCK", "GEGENZUG")
                      and z.text.startswith(t.id + ":")), None)
        if rueck is not None:
            davor = [z for z in zeilen if z.nr < rueck.nr and z.zeit == rueck.zeit]
            weg = next((z for z in reversed(davor) if z.art == "WEG"), None)
            if weg is not None:
                nach = weg.text.partition(": ")[0].partition(" → ")[2]
                return f"Weg wechselt auf {_weg_name(nach)}"
            fakt = next((z for z in reversed(davor) if z.art == "FAKT"), None)
            if fakt is not None:
                return sauber(fakt.text.split(" von ")[0]) or ""
        return "nicht mehr nötig"
    return _platzhalter(t.soll.detail("grund")) or (v.weg.grund if v.weg else "")


def _ticket_dict(p, v, key: str, kinder: list[dict], tiefe_: int, gesendet: dict) -> dict[str, Any]:
    t = v.tickets[key]
    s = t.soll
    fg = t.freigabe
    eltern = s.eltern if s.eltern in v.tickets else None
    out = {
        "id": t.id, "abteilung": s.abteilung, "an": s.detail("an") or s.abteilung, "aktion": s.aktion,
        "ergebnis": _platzhalter(s.ergebnis), "frist": _iso(s.frist), "status": t.status,
        "arbeitsstand": t.arbeitsstand,
        "rueckbau": RUECKBAU_JSON.get(t.rueckbau, t.rueckbau),
        "grund": _grund(p, v, key, t), "betrag_eur": s.betrag_eur,
        "freigabe": ({"von": fg.von, "zeit": _iso(fg.zeit), "betrag_eur": fg.betrag, "umfang": fg.umfang}
                     if fg else None),
        "geaendert": t.letzte_art == "GEÄNDERT", "kinder": kinder,
        # zusätzlich (Vertrag erlaubt neue Felder)
        "schluessel": key, "eltern": f"V{v.id}/{eltern}" if eltern else None, "tiefe": tiefe_,
        "freigabe_bei": t.freigabe_bei, "betrag_offen": s.betrag_offen, "letzte_art": t.letzte_art,
        "letzte_zeile": t.letzte_zeile,
    }
    if s.aktion in ("nachricht", "angebot"):
        out["text"] = sauber(s.detail("text")) or None
        out["gesendet_um"] = _iso(gesendet.get(t.id))
    return out


def _baum_daten(p, v) -> list[dict[str, Any]]:
    kinder = _kinder(v)
    gesendet = {n["ticket"]: n.get("zeit") for msgs in getattr(p.aw, "gast_nachrichten", {}).values()
                for n in msgs}

    def knoten(key: str, tiefe_: int) -> dict[str, Any]:
        unter = [knoten(k, tiefe_ + 1) for k in kinder.get(key, [])]
        return _ticket_dict(p, v, key, unter, tiefe_, gesendet)

    return [knoten(k, 0) for k in kinder.get(None, [])]


def alle_tickets(tickets: list[dict]):
    for t in tickets:
        yield t
        yield from alle_tickets(t.get("kinder") or [])


def _wohnung_daten(p, v) -> dict | None:
    if v.wohnung_ids:
        try:
            w = p.welt.wohnung(v.wohnung_ids[0])
            return {"id": w.id, "name": w.name, "haus": w.haus}
        except KeyError:
            return {"id": v.wohnung_ids[0], "name": None, "haus": v.haus_id}
    return {"id": None, "name": None, "haus": v.haus_id} if v.haus_id else None


def _gast_daten_kurz(p, v) -> dict | None:
    d = v.dringlichkeit
    res_id = d.reservierung_id if d else None
    if not res_id:
        return None
    try:
        r = p.kalender.reservierung(res_id)
        return {"reservierung_id": r.id, "name": r.gast_name, "sprache": r.sprache}
    except KeyError:
        return {"reservierung_id": res_id, "name": None, "sprache": None}


def _faktenblatt(fb) -> list[str]:
    if isinstance(fb, list):
        return [sauber(str(x)) for x in fb]
    out = []
    for k, wert in (fb or {}).items():
        if isinstance(wert, list):
            out += [sauber(x if isinstance(x, str) else f"{k}: {x}") for x in wert[:5]]
        elif wert:
            out.append(sauber(f"{k}: {wert}"))
    return out


def _freigaben_offen(p, v, tickets: list[dict]) -> list[dict[str, Any]]:
    out = []
    for t in alle_tickets(tickets):
        if t["status"] != "wartet_freigabe":
            continue
        seit = next((z.zeit for z in reversed(p.protokoll.zeilen)
                     if z.vorgang_id == v.id and z.art == "FREIGABE" and z.text.startswith(t["id"] + ":")), None)
        out.append({"ticket_id": t["id"], "betrag_eur": t["betrag_eur"], "wofuer": t["ergebnis"],
                    "bei": t.get("freigabe_bei"), "seit": _iso(seit), "grund": t["grund"]})
    return out


def _dringlichkeit(v) -> dict | None:
    d = v.dringlichkeit
    if d is None:
        return None
    return {"gast": d.gast, "reparatur": d.reparatur, "grund": _platzhalter(d.grund),
            "quelle": "lage" if v.wert("lage") else "regel"}


def _weg_daten(p, v) -> dict | None:
    if v.weg is None:
        return None
    verlauf = _weg_zeilen(p, v)
    vorher = next((e["von"] for e in reversed(verlauf) if e["nach"] == WEG_JSON.get(v.weg.name, v.weg.name)),
                  None)
    return {
        "aktuell": WEG_JSON.get(v.weg.name, v.weg.name), "vorher": vorher, "grund": v.weg.grund,
        "entscheider": entscheider_json(v.weg.entscheider),
        "kostenkarte": [{"weg": WEG_JSON.get(k.name, k.name), "betrag_eur": round(sum(b for _, b in k.kosten), 2),
                         "posten": ", ".join(text for text, _ in k.kosten), "entscheider": entscheider_json(k.entscheider),
                         "gewaehlt": k.name == v.weg.name} for k in v.karte],
        "verlauf": verlauf,
    }


def _objekt_bezug(v) -> str:
    if v.objekt and v.objekt != "wohnung":
        return v.objekt
    return v.wohnung_ids[0] if v.wohnung_ids else ""


def _runde_seit(v) -> datetime:
    """Beginn der laufenden Runde: letzter Wechsel von `defekt` nein → ja (wie der Kern;
    bei Wächter-Vorgängen nach R55 zählt der erste Tagebuch-Eintrag vor der Eröffnung)."""
    beginn, vorher = min([v.eroeffnet_um, *(e.gemeldet_um for e in v.tagebuch)]), None
    bezug = _objekt_bezug(v)
    for e in sorted((e for e in v.tagebuch if e.fakt == "defekt" and e.bezug == bezug),
                    key=lambda e: (e.gemeldet_um, e.nr)):
        if e.wert == "ja" and vorher == "nein":
            beginn = e.gemeldet_um
        vorher = e.wert
    return beginn


def stufe_von(v) -> int:
    """Stufe 0–5 (Spec §17.10, Vertrag §5): 1 Symptom beendet, 2 Funktion wiederhergestellt,
    3 Nachweis, 4 Gast informiert, 5 Gast bestätigt. Pflegt der Kern `v.stufe` (Task 25),
    gilt das; sonst abgeleitet aus Fakten der laufenden Runde und Status:
    `defekt=nein` oder `symptom_beendet` → 1; `funktion_ok` → 2; `nachweis` → 3;
    `defekt=nein` von einer Abteilung (nicht Gast) setzt 1–3 zugleich (R40), vom Gast 1–2;
    Behoben-Nachricht dieser Runde gesendet oder Status `geloest` → 4; `erledigt` → 5."""
    if v.stufe and v.stufe > 0:
        return v.stufe
    if v.status == "erledigt":
        return 5
    seit = _runde_seit(v)

    def aktuell(fakt: str) -> list:
        return [e for (f, _), e in v.geltend.items() if f == fakt and e.gemeldet_um >= seit]

    def ja(fakt: str) -> bool:
        return any(e.wert not in ("", "nein") for e in aktuell(fakt))

    bezug = _objekt_bezug(v)
    defekt = v.geltend.get(("defekt", bezug))
    behoben = defekt is not None and defekt.wert == "nein" and defekt.gemeldet_um >= seit
    durch_abteilung = behoben and defekt.rolle != "gast"
    stufe = 0
    if behoben or ja("symptom_beendet"):
        stufe = 1
    if behoben or ja("funktion_ok"):
        stufe = 2
    if stufe >= 2 and (durch_abteilung or ja("nachweis")):
        stufe = 3
    gesendet = any(f"/behoben#{v.runde}" in key and t.status in ("ausgefuehrt", "erledigt")
                   for key, t in v.tickets.items())
    if v.status == "geloest" or (stufe >= 3 and gesendet):
        stufe = max(stufe, 4)
    return stufe


def vorgang_daten(p, vorgang_id: int) -> dict[str, Any]:
    """GET /vorgang/{id}: ein Vorgang vollständig, Form wie `docs/api-beispiel/vorgang.json`.

    `status` des Vorgangs: `offen | geloest | erledigt` (R40: `geloest` = Stufen 1–4 erfüllt,
    wartet auf die Bestätigung des Gastes; `erledigt` = bestätigt oder kein Gast da).
    `stufe` 0–5 aus `stufe_von`. `weg.entscheider` und `kostenkarte[].entscheider` als Rolle
    (`lead_objektbetreuung`, `zentrale_planung`, `lead_gaesteservice`)."""
    v = _vorgang(p, vorgang_id)
    tickets = _baum_daten(p, v)
    weg = _weg_daten(p, v)
    k = v.kette
    fb = p.finanzbuch
    abgelehnt = {id(b) for _, b in v.widersprueche}
    zeilen = [z for z in p.protokoll.zeilen if z.vorgang_id == v.id]
    return {
        "id": v.id, "titel": titel(v), "fallart": v.fallart, "objekt": v.objekt, "status": v.status,
        "stufe": stufe_von(v), "runde": v.runde, "wohnung": _wohnung_daten(p, v), "gast": _gast_daten_kurz(p, v),
        "dringlichkeit": _dringlichkeit(v),
        "weg": weg,
        "kette": ({"gast_bis": _iso(k.gast_bis), "luecke_tage": k.luecke_tage,
                   "naechste_anreise": _iso(k.naechste_anreise), "anreise_gefaehrdet": k.gefaehrdet,
                   "reparatur_fruehestens": _iso(k.reparatur_fruehestens)} if k else None),
        "faktenblatt": _faktenblatt(v.faktenblatt),
        "tickets": tickets,
        "freigaben_offen": _freigaben_offen(p, v, tickets),
        "finanzen": {"zugesagt_eur": fb.zugesagt(v.id), "gebucht_eur": fb.gebucht(v.id),
                     "buchungen": [{"zeit": _iso(b.zeit), "art": b.art, "betrag_eur": b.betrag,
                                    "ticket": b.ticket_id, "bezug": b.bezug}
                                   for b in fb.alle() if b.vorgang_id == v.id]},
        "tagebuch": [{"nr": e.nr, "zeit": _iso(e.gemeldet_um), "rolle": e.rolle, "absender": e.absender,
                      "fakt": e.fakt, "wert": sauber(e.wert), "bezug": e.bezug,
                      "wirkung": "widerspruch" if id(e) in abgelehnt else "uebernommen"}
                     for e in v.tagebuch if e.fakt not in ("lage", "lage_schluessel")],
        "protokoll": [_platzhalter(p.protokoll.als_text(z)) for z in zeilen],
        # zusätzlich
        "kostenkarte": weg["kostenkarte"] if weg else [],
        "eroeffnet_um": _iso(v.eroeffnet_um), "umfang": v.umfang, "ursache": v.ursache,
        "baum_text": baum(v, p.welt),
    }


def vorgaenge_liste(p) -> list[dict[str, Any]]:
    """GET /vorgaenge: Felder aus §5, `weg` nur mit `aktuell`."""
    out = []
    for vid in p.vorgaenge:
        d = vorgang_daten(p, vid)
        out.append({
            **{f: d[f] for f in ("id", "titel", "fallart", "objekt", "status", "stufe", "wohnung", "gast",
                                 "dringlichkeit")},
            "weg": {"aktuell": (d["weg"] or {}).get("aktuell")},
            "offene_tickets": sum(1 for t in alle_tickets(d["tickets"]) if t["status"] in OFFEN),
            "freigaben_offen": d["freigaben_offen"],
        })
    return out


def abteilung_daten(p, name: str) -> list[dict[str, Any]]:
    """GET /abteilung/{name}: flache Liste, Treffer auf `abteilung`, `an` oder `freigabe_bei`."""
    n = name.strip().lower()
    out = []
    for vid in p.vorgaenge:
        d = vorgang_daten(p, vid)
        for t in alle_tickets(d["tickets"]):
            if n in {str(t.get("abteilung") or "").lower(), str(t.get("an") or "").lower(),
                     str(t.get("freigabe_bei") or "").lower()}:
                out.append({**t, "vorgang_id": d["id"], "vorgang_titel": d["titel"]})
    return out


def gast_ticket(ticket_id: str | None, version: int) -> str | None:
    """Ticket-ID einer Gastnachricht ohne Vorgang und Abteilung, Version als `.v<n>`:
    `V1/gaestekommunikation/info/<res>/<code>#<runde>[.<stand>]` → `<res>/<code>#<runde>.v<n>`."""
    if not ticket_id:
        return None
    teile = re.sub(r"^V\d+/", "", str(ticket_id)).split("/")[1:]   # ohne Abteilung
    if teile and teile[0] == "info":
        teile = teile[1:]
    rest = "/".join(teile)
    kopf, raute, runde = rest.rpartition("#")
    if raute:
        rest = f"{kopf}#{runde.split('.')[0]}"
    return f"{rest}.v{version}"


def gast_daten(p, res_id: str) -> dict[str, Any]:
    """GET /gast/{res}: was der Gast sieht. Keine Abteilungen, keine Beträge, keine Codes.
    `vorgaenge[].status`: `offen | geloest | erledigt`. Je Nachricht zusätzlich `ticket`
    (verkürzte ID, siehe `gast_ticket`) und `gesendet_um` (Sendezeit)."""
    vorgaenge = []
    for v in p.vorgaenge.values():
        d = v.dringlichkeit
        if not d or d.reservierung_id != res_id:
            continue
        if v.status == "erledigt":
            schritt = "Erledigt."
        elif v.status == "geloest":
            schritt = "Behoben. Bitte kurz bestätigen, ob alles wieder funktioniert."
        else:
            schritt = GAST_SCHRITT.get(v.weg.name if v.weg else "", "Wir kümmern uns darum.")
        fristen = sorted(t.soll.frist for t in v.tickets.values() if t.soll.frist and t.status in OFFEN)
        vorgaenge.append({"titel": titel(v), "status": v.status, "naechster_schritt": schritt,
                          "naechstes_update": _iso(fristen[0]) if fristen else None})
    nachrichten = []
    gezaehlt: dict[str, int] = {}
    for n in getattr(p.aw, "gast_nachrichten", {}).get(res_id, []):
        basis = str(n.get("ticket", "")).split("#")[0]
        gezaehlt[basis] = gezaehlt.get(basis, 0) + 1
        nachrichten.append({"zeit": _iso(n.get("zeit")), "text": sauber(n.get("text")),
                            "version": gezaehlt[basis], "ticket": gast_ticket(n.get("ticket"), gezaehlt[basis]),
                            "gesendet_um": _iso(n.get("zeit"))})
    nachrichten.sort(key=lambda x: x["zeit"] or "")
    return {"reservierung_id": res_id, "vorgaenge": vorgaenge, "nachrichten": nachrichten}


def _vorgang_von(ticket_id: str | None) -> int | None:
    m = re.match(r"V(\d+)/", ticket_id or "")
    return int(m.group(1)) if m else None


def finanzen_daten(p) -> dict[str, Any]:
    """GET /finanzen: Buchungen (mit `vorgang_id`) und Saldo je Vorgang."""
    fb = p.finanzbuch
    buchungen = [{"id": b.id, "zeit": _iso(b.zeit), "art": b.art, "betrag_eur": b.betrag, "ticket": b.ticket_id,
                  "bezug": b.bezug, "grund": b.grund, "vorgang_id": b.vorgang_id} for b in fb.alle()]
    buchungen.sort(key=lambda b: b["zeit"] or "")
    je_vorgang = [{"vorgang_id": v.id, "titel": titel(v), "zugesagt_eur": fb.zugesagt(v.id),
                   "gebucht_eur": fb.gebucht(v.id)} for v in p.vorgaenge.values()]
    return {"buchungen": buchungen, "je_vorgang": je_vorgang,
            "summe": {"zugesagt_eur": sum(x["zugesagt_eur"] for x in je_vorgang),
                      "gebucht_eur": sum(x["gebucht_eur"] for x in je_vorgang)}}


def lager_daten(p) -> dict[str, Any]:
    """GET /lager: Bestand und Bewegungen."""
    return {"bestand": p.lager.bestaende(),
            "bewegungen": [{"id": b["id"], "zeit": _iso(b.get("zeit")), "art": b.get("art"), "teil": b.get("teil"),
                            "menge": b.get("menge"), "ticket": b.get("ticket_id"), "bezug": b.get("bezug"),
                            "vorgang_id": _vorgang_von(b.get("ticket_id"))} for b in p.lager.bewegungen()]}


def waechter_daten(p) -> list[dict[str, Any]]:
    """GET /waechter: Funde (`art, wohnung, erkannt_um, unentdeckt_seit, vorgang_id, text`).
    Solange die Pipeline keine Wächter hat (Tasks 26–29): leere Liste."""
    funde = getattr(p, "waechter_funde", None)
    return list(funde() if callable(funde) else funde or [])


def protokoll_daten(p, seit: int = 0) -> dict[str, Any]:
    """GET /protokoll?seit=n: Zeilen ab Nummer n (einschließlich) und die Nummer für die nächste Abfrage."""
    zeilen = [{"nr": z.nr, "zeit": f"{z.zeit:%H:%M}", "art": z.art, "text": _platzhalter(z.text),
               "vorgang_id": z.vorgang_id, "zeitpunkt": _iso(z.zeit)}
              for z in p.protokoll.zeilen if z.nr >= seit]
    letzte = p.protokoll.zeilen[-1].nr if p.protokoll.zeilen else 0
    return {"zeilen": zeilen, "naechste": letzte + 1}
