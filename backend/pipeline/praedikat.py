"""Prädikate über den Pipeline-Stand (Spec §34, R49).

`pruefen(ausdruck, p, welt) -> (ok, begruendung)` wertet einen JSON-Ausdruck aus einem
Szenario aus. Wohnungen und Reservierungen stehen als Situationsnummer `Sxx` und werden
über `welt.aufloesen` zu IDs. Texte werden nur mit Werten zur Laufzeit verglichen:
`{name:Sxx}` → Name der Wohnung, `{wohnung:Sxx}` → Wohnungs-ID, `{res:Sxx}` → Reservierungs-ID.

Formen: `ticket`, `vorgang`, `fakt`, `nachricht`, `protokoll`, `kein`, `alle`, `eines`,
`geheim_sauber`. Hier steht keine Situation und kein Paket-Text.
"""
from __future__ import annotations

import re
from datetime import datetime

from pipeline.einstellungen import TZ

_PLATZ = re.compile(r"\{(name|wohnung|res):([^{}]+)\}")
_TICKET_PRAEFIX = re.compile(r"^V\d+/")

# ---------- geheim_sauber ----------
#
# Regel: Ein Text ist sauber, wenn er keine freistehende Folge von mindestens 4 Ziffern
# enthält. Vorher werden entfernt (sie sind nie Codes):
#   - Geheim-Tokens `[geheim:abcd]` (enthalten ohnehin keine Ziffern) und Platzhalter
#     `{geheim:<schlüssel>}` (der Schlüssel nennt Schloss, Buchung, Haus, nie den Wert),
#   - Ticket-Schlüssel und Ticket-IDs (`V1/…#1`, alles mit `/` und `#<runde>`),
#   - bekannte Kennungsformen: kleingeschriebenes Präfix aus ≥ 3 Buchstaben, `-` oder `_`,
#     dann ein Teil mit Buchstaben, danach beliebige Teile (`rsv-mini00000001`, `unt-…`,
#     `waechter-akku-…`, `sml-…`, `kne-…`, `mail-mini-0001`), sowie Signal-IDs
#     `<quelle>-<10 hex>` (`chat-1a2b3c4d5e`, auch wenn der Hash zufällig nur Ziffern hat).
#     „PIN-4711“, „Code-4711“, „Keybox_9182“ sind keine Kennungen und bleiben Verstöße,
#   - ISO-Datum und -Zeit (`2026-12-03`, `2026-12-03T09:00:00+01:00`), deutsches Datum
#     (`03.12.2026`), Uhrzeiten (`09:00`); jeweils nur ohne weitere Ziffer danach,
#   - Beträge mit Dezimalstelle und Währung (`95,00 €`, `1234.50 EUR`); „1234,56“ allein
#     ist ein Verstoß.
# Was übrig bleibt und 4–8 (oder mehr) Ziffern am Stück hat, auch mit `#` am Ende, ist ein
# Verstoß. Ein echter Code („4711“, „12345678“, „9182#“) wird so immer gefunden.
_ERLAUBT = re.compile("|".join([
    r"\[geheim(?::[a-p]{4})?\]",
    r"\{geheim:[^{}]*\}",                              # Platzhalter (Spec §21), nie ein Wert
    r"\bV\d+/\S+",                                    # Ticket-ID
    r"\b[a-z_]+/\S*#\d+(?:\.\w+)?",                    # Ticket-Schlüssel
    r"\b[a-z]{3,}-[0-9a-f]{10}\b(?!-)",                # Signal-ID
    r"\b[a-z]{3,}[-_][A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*(?![-_\w])",   # Kennungen
    r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?(?!\d)",
    r"\b\d{1,2}\.\d{1,2}\.\d{2,4}(?!\d)",
    r"\b\d{1,2}:\d{2}(?::\d{2})?(?!\d)",
    r"\b\d+[.,]\d{2}\s?(?:€|EUR)",
    r"\b\d{4}(?:\.\d{4}){1,3}\b(?!\.?\d)",             # Objekt-Hierarchie (Stadt.Anlage.Haus), kein Code
]))
_CODE = re.compile(r"(?<![0-9A-Za-z])\d{4,}#?(?![0-9A-Za-z])")   # `_`/`-` davor zählt nicht als Kennung


def ziffern_verstoesse(text: str, kennungen=frozenset()) -> list[str]:
    """Ziffernfolgen ≥ 4, die keine Ticket-Schlüssel, IDs, Zeiten oder Beträge sind.
    `kennungen`: bekannte rein numerische IDs der Welt (Auftrags-IDs des Reinigungssystems),
    die als ganze Ziffernfolge stehen dürfen."""
    if not text:
        return []
    rest = _ERLAUBT.sub(" ", str(text))
    return [f for f in _CODE.findall(rest) if f.rstrip("#") not in kennungen or f.endswith("#")]


def _auftrags_ids(welt) -> frozenset[str]:
    """Auftrags-IDs der Welt (`jobId`): Kennungen, nie Codes (K5)."""
    return frozenset(a["id"] for a in getattr(welt, "auftraege", None) or [] if a.get("id"))


_BETRAG_KEYS = frozenset({"offen", "betrag", "betrag_eur", "kosten_eur", "vorschlag_eur", "gefordert_eur"})


def _detail_text(k: str, w: str) -> str:
    if k in _BETRAG_KEYS:
        try:
            float(str(w))
            return ""
        except ValueError:
            pass
    return w


def _texte(p):
    """Alles, was Protokoll und Sichten zeigen: Protokollzeilen, Tickets, Vorgangs-Texte,
    gespeicherte Gastnachrichten (mit Platzhaltern)."""
    for z in p.protokoll.zeilen:
        yield f"Protokoll {z.nr}", z.text
    for v in p.vorgaenge.values():
        for i, text in enumerate(v.nachrichten):
            yield f"V{v.id} Nachricht {i + 1}", text
        if v.weg is not None:
            yield f"V{v.id} Weg", v.weg.grund
        if v.dringlichkeit is not None:
            yield f"V{v.id} Dringlichkeit", v.dringlichkeit.grund
        for t in v.tickets.values():
            yield t.id, " ".join([t.soll.ergebnis, t.arbeitsstand, *t.notizen,
                                  *(_detail_text(k, w) for k, w in t.soll.details)])
    for res, liste in getattr(p.aw, "gast_nachrichten", {}).items():
        for i, n in enumerate(liste):
            yield f"Gastnachricht {res} {i + 1}", n.get("text", "")


def _geheim_sauber(p) -> tuple[bool, str]:
    funde = []
    kennungen = _auftrags_ids(getattr(p, "welt", None))
    for wo, text in _texte(p):
        n = len(ziffern_verstoesse(text, kennungen))
        if n:
            funde.append(f"{wo} ({n})")
    if funde:   # Begründung nennt nur den Ort, nie die Ziffern
        return False, "Ziffernfolge ≥ 4 in: " + ", ".join(funde[:10])
    return True, "kein Code im Klartext"


# ---------- Hilfen ----------

def _wohnung(welt, kennung: str | None) -> str | None:
    return welt.aufloesen(kennung, "wohnung") if kennung else None


def _res(welt, kennung: str | None) -> str | None:
    return welt.aufloesen(kennung, "reservierung") if kennung else None


def einsetzen(text: str, welt) -> str:
    """Ersetzt `{name:Sxx}`, `{wohnung:Sxx}`, `{res:Sxx}` durch Werte aus der Welt."""
    def ersetzen(m: re.Match) -> str:
        art, kennung = m.group(1), m.group(2)
        if art == "res":
            return welt.aufloesen(kennung, "reservierung")
        wid = welt.aufloesen(kennung, "wohnung")
        if art == "wohnung":
            return wid
        try:
            return welt.wohnung(wid).name
        except KeyError:
            return m.group(0)
    return _PLATZ.sub(ersetzen, text)


def _zeit(text: str) -> datetime:
    zeit = datetime.fromisoformat(text)
    return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)


def _schluessel(ticket_id: str) -> str:
    return _TICKET_PRAEFIX.sub("", ticket_id)


def _geaendert_um(p, t) -> datetime | None:
    """Zeit der letzten Änderung (Protokollzeile), sonst Ausführung."""
    if t.letzte_zeile and 0 < t.letzte_zeile <= len(p.protokoll.zeilen):
        return p.protokoll.zeilen[t.letzte_zeile - 1].zeit
    return t.ausgefuehrt_um


# ---------- Formen ----------

def _ticket(a: dict, p, welt) -> tuple[bool, str]:
    praefix = a["schluessel_beginnt"]
    wohnung, res = _wohnung(welt, a.get("wohnung")), _res(welt, a.get("res"))
    vor = _zeit(a["vor"]) if a.get("vor") else None
    kandidaten = []
    for v in p.vorgaenge.values():
        if wohnung and wohnung not in v.wohnung_ids:
            continue
        for t in v.tickets.values():
            if not t.soll.schluessel.startswith(praefix):
                continue
            kandidaten.append(t)
            if res and not (res in t.soll.schluessel or t.soll.detail("res") == res
                            or (v.dringlichkeit and v.dringlichkeit.reservierung_id == res)):
                continue
            if a.get("status") and t.status not in a["status"]:
                continue
            if vor is not None:
                um = _geaendert_um(p, t)
                if um is None or um >= vor:
                    continue
            if any(t.soll.detail(k) != str(w) for k, w in (a.get("detail") or {}).items()):
                continue
            return True, f"Ticket {t.id} ({t.status})"
    if not kandidaten:
        return False, f"kein Ticket beginnt mit {praefix}"
    return False, f"kein passendes Ticket {praefix}: " + ", ".join(
        f"{t.id} ({t.status})" for t in kandidaten[:5])


def _vorgaenge(a: dict, p, welt):
    wohnung = _wohnung(welt, a.get("wohnung"))
    for v in p.vorgaenge.values():
        if wohnung and wohnung not in v.wohnung_ids:
            continue
        if a.get("fallart") and v.fallart != a["fallart"]:
            continue
        yield v


def _vorgang(a: dict, p, welt) -> tuple[bool, str]:
    gesehen = []
    for v in _vorgaenge(a, p, welt):
        gesehen.append(f"V{v.id} {v.fallart} {v.status}")
        if a.get("objekt_beginnt") and not (v.objekt or "").startswith(a["objekt_beginnt"]):
            continue
        if a.get("status") and v.status not in a["status"]:
            continue
        if a.get("reparatur") and (v.dringlichkeit is None or v.dringlichkeit.reparatur != a["reparatur"]):
            continue
        if a.get("weg") and (v.weg is None or v.weg.name != a["weg"]):
            continue
        return True, f"Vorgang V{v.id} ({v.fallart}, {v.status})"
    return False, "kein passender Vorgang" + (": " + ", ".join(gesehen[:5]) if gesehen else "")


def _fakt(a: dict, p, welt) -> tuple[bool, str]:
    name = a["fakt"]
    wert = einsetzen(str(a["wert"]), welt) if a.get("wert") is not None else None
    gefunden = []
    for v in _vorgaenge(a, p, welt):
        for (fakt, bezug), w in v.stand.items():
            if fakt != name:
                continue
            gefunden.append(f"V{v.id} {fakt}={w}")
            if wert is None or w == wert:
                return True, f"V{v.id}: {fakt}={w}"
    if not gefunden:
        return False, f"Fakt {name} fehlt"
    return False, f"Fakt {name} hat andere Werte: " + ", ".join(gefunden[:5])


def _nachricht_code(n: dict, res: str) -> str:
    if n.get("code"):
        return n["code"]
    schluessel = _schluessel(n.get("ticket") or "")
    if f"/{res}/" in schluessel:
        schluessel = schluessel.split(f"/{res}/", 1)[1]
    return schluessel.split("#", 1)[0]


def _nachricht(a: dict, p, welt) -> tuple[bool, str]:
    res = _res(welt, a["res"])
    vor = _zeit(a["vor"]) if a.get("vor") else None
    treffer = []
    for n in getattr(p.aw, "gast_nachrichten", {}).get(res, []):
        if a.get("code_beginnt") and not _nachricht_code(n, res).startswith(a["code_beginnt"]):
            continue
        if vor is not None and (n.get("zeit") is None or n["zeit"] >= vor):
            continue
        treffer.append(n)
    mindestens = int(a.get("anzahl_min", 1))
    ok = len(treffer) >= mindestens
    return ok, f"{len(treffer)} Nachricht(en) an {a['res']} (mindestens {mindestens})"


def _protokoll(a: dict, p, welt) -> tuple[bool, str]:
    enthaelt = einsetzen(a["enthaelt"], welt) if a.get("enthaelt") else None
    zeilen = [z for z in p.protokoll.zeilen
              if z.art == a["art"] and (enthaelt is None or enthaelt in z.text)]
    if a.get("anzahl") is not None:
        ok = len(zeilen) == int(a["anzahl"])
        return ok, f"{len(zeilen)} Zeile(n) {a['art']} (erwartet {a['anzahl']})"
    return bool(zeilen), f"{len(zeilen)} Zeile(n) {a['art']}"


def pruefen(ausdruck: dict, p, welt) -> tuple[bool, str]:
    """Wertet einen Ausdruck aus und liefert (Ergebnis, Begründung)."""
    if not isinstance(ausdruck, dict) or len(ausdruck) != 1:
        raise ValueError(f"Prädikat braucht genau eine Form: {ausdruck!r}")
    (form, a), = ausdruck.items()
    if form == "ticket":
        return _ticket(a, p, welt)
    if form == "vorgang":
        return _vorgang(a, p, welt)
    if form == "fakt":
        return _fakt(a, p, welt)
    if form == "nachricht":
        return _nachricht(a, p, welt)
    if form == "protokoll":
        return _protokoll(a, p, welt)
    if form == "kein":
        ok, grund = pruefen(a, p, welt)
        return not ok, f"nicht ({grund})"
    if form == "alle":
        gruende = []
        for teil in a:
            ok, grund = pruefen(teil, p, welt)
            if not ok:
                return False, grund
            gruende.append(grund)
        return True, "; ".join(gruende)
    if form == "eines":
        gruende = []
        for teil in a:
            ok, grund = pruefen(teil, p, welt)
            if ok:
                return True, grund
            gruende.append(grund)
        return False, "keines: " + "; ".join(gruende)
    if form == "geheim_sauber":
        return _geheim_sauber(p)
    raise ValueError(f"Unbekannte Prädikat-Form: {form}")
