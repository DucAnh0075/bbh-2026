"""Workflow „Wissenskonflikt“ (Spec §22, §17.4, §18 W10).

Was wir gesagt haben, stimmt oder wird korrigiert. Quellen eines Konflikts:
1. Behauptung gegen Daten: der Kern prüft jede Behauptung mit `widerspricht` und legt bei
   einem Treffer den Fakt `behauptung` (JSON mit quelle, aussage, zitat, grund, res) an.
2. Abgleich (Stufe 5): `abgleich(p, jetzt)` fragt `p.ki.pruefen` je Wohnung mit Anwesenheit
   oder Anreise in 7 Tagen; nur Konflikte mit zwei wörtlichen Zitaten werden Fakt `konflikt`.
3. Veraltet (W10): ein Eintrag zu einem Gerät ist älter als die letzte abgeschlossene
   Wartung in der Wohnung (`veraltet(blatt)`, aus dem Faktenblatt erkannt).
4. Störung: solange ein Haus-Vorgang offen ist, sind Einträge zu seinem Thema gesperrt
   (`stoerungen(p, jetzt)` meldet Fakt `stoerung`).

Soll: Korrektur an den Gast mit Überbrückung, Revision `objektbetreuung/wissen/<eintrag>#r`
mit Sperre (`wissen_sperren`) bis zur Revision, Frage an `lead_objektbetreuung`, wenn unklar
ist, welche Quelle stimmt, Inserat-Korrektur, Verknüpfung mit offenem Reparaturauftrag statt
eines zweiten Auftrags und „Liefertermin klären“, wenn der Auftrag kein Datum hat.
Workflows lesen keine Uhr (R17); Daten nur über `v.faktenblatt`, `k.kalender`, `k.wissen`.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from pipeline import regeln
from pipeline.modell import Meldung, Signal, SollTicket, Verstaendnis, Vorgang

QUELLE = "Spec §22, §17.4, §18 W10"
FAKTEN: set[str] = {
    "behauptung", "konflikt", "veraltet", "stoerung", "stoerung_ende",
    "wissen_korrigiert", "wissen_gesperrt", "code_bestaetigt", "termin", "ergebnis",
}

# Ausstattungsstatus, bei dem „vorhanden“/„funktioniert“ falsch ist (Spec §22 Quelle 1).
KAPUTT = frozenset({"out_of_order", "not_available"})
# Thema (Tag eines Wissenseintrags) → Geräte der Ausstattung. Ergänzt `regeln.THEMA_GERAET`.
THEMA_GERAETE: dict[str, tuple[str, ...]] = {
    **{thema: (geraet,) for thema, geraet in regeln.THEMA_GERAET.items()},
    "laundry": ("Washing machine", "Dryer"),
}
# Gegenstand einer Behauptung ohne Gerät → Themen der Wissenseinträge.
GEGENSTAND_THEMEN: dict[str, tuple[str, ...]] = {
    "haustiere": ("house_rules", "pets"), "besuch": ("house_rules",),
    "parken": ("parking",), "zugang": ("access",), "wlan": ("wifi",),
}
# Thema → Symptome eines Haus-Vorgangs, während denen Einträge gesperrt sind.
THEMA_SYMPTOME: dict[str, frozenset[str]] = {
    "hot_water": frozenset({"kein_warmwasser", "therme_stoerung"}),
    "heating": regeln.FAMILIE["heizung"],
    "technical": regeln.FAMILIE["heizung"] | frozenset({"kein_strom"}),
    "wifi": regeln.FAMILIE["internet"],
    "internet": regeln.FAMILIE["internet"],
    "electricity": frozenset({"kein_strom"}),
}
# Themen, bei denen eine Klärung über `code_bestaetigt` läuft (Zugang, Codes).
CODE_THEMEN = frozenset({"access", "zugang", "code"})
ABGLEICH_TAGE = 7
MIN_ZITAT = 8
REVISION_FRIST = timedelta(hours=24)
GRUND_MARKE = "Wissenskonflikt V"

VORLAGE = {
    "de": "Korrektur zu unserer letzten Nachricht: {was} in {wohnung} ist zurzeit nicht "
          "nutzbar ({grund}). Bis dahin: {tipp}. Entschuldigen Sie die falsche Auskunft.",
    "en": "A correction to our last message: {was} in {wohnung} is currently not available "
          "({grund}). In the meantime: {tipp}. We apologise for the wrong information.",
}
VORLAGE_REGEL = {
    "de": "Korrektur zu unserer letzten Nachricht: {grund}. Entschuldigen Sie die falsche Auskunft.",
    "en": "A correction to our last message: {grund}. We apologise for the wrong information.",
}
TIPP_LEER = {"de": "wir melden uns mit einer Lösung", "en": "we will get back to you with a solution"}


# ---------- Regel (Kern, §22 Quelle 1) ----------

def stammdaten(welt, wohnung_ids) -> dict:
    """Stammdaten der Wohnungen für das Faktenblatt (Vorschlag KERN-BEDARF: `fakten.abrufen`
    legt sie unter `stammdaten` ab)."""
    alle = getattr(welt, "wohnungen", None) or {}
    return {w: {"plaetze": alle[w].plaetze, "betten": alle[w].betten,
                "haustiere_max": alle[w].haustiere_max, "babys_max": alle[w].babys_max}
            for w in wohnung_ids if w in alle}


def widerspricht(b, faktenblatt: dict) -> str | None:
    """Grund, wenn die Behauptung `b` den strukturierten Daten widerspricht, sonst None.

    Regeln: Ausstattung `out_of_order`/`not_available` gegen `vorhanden`/`funktioniert`
    (und `nicht_vorhanden` gegen ein funktionierendes Gerät); `haustiere` `erlaubt`/
    `auf_anfrage` gegen `haustiere_max == 0`; `besuch` `erlaubt` gegen die Höchstbelegung."""
    gegenstand = (b.gegenstand or "").strip().lower()
    for a in faktenblatt.get("ausstattung", []):
        if a["name"].strip().lower() != gegenstand:
            continue
        if b.aussage in ("vorhanden", "funktioniert") and a["status"] in KAPUTT:
            notiz = f", {a['notiz']}" if a.get("notiz") else ""
            return f"{a['name']} ist laut Ausstattung {a['status']}{notiz}"
        if b.aussage == "nicht_vorhanden" and a["status"] == "operational":
            return f"{a['name']} steht in der Ausstattung"
        return None
    stamm = faktenblatt.get("stammdaten") or {}
    if gegenstand in ("haustiere", "haustier") and b.aussage in ("erlaubt", "auf_anfrage"):
        if any(s.get("haustiere_max") == 0 for s in stamm.values()):
            return "Haustiere sind laut Wohnung nicht erlaubt (haustiere_max 0)"
    if gegenstand == "besuch" and b.aussage == "erlaubt":
        plaetze = [s["plaetze"] for s in stamm.values() if s.get("plaetze")]
        if plaetze:
            return f"Höchstbelegung {min(plaetze)} Personen, Besuch zählt mit"
    return None


# ---------- Hilfen ----------

def _blatt(v) -> dict:
    return v.faktenblatt if isinstance(v.faktenblatt, dict) else {}


def _json(wert: str | None) -> dict:
    try:
        roh = json.loads(wert or "")
    except ValueError:
        return {}
    return roh if isinstance(roh, dict) else {}


def _zeit(wert) -> datetime | None:
    if isinstance(wert, datetime):
        return wert
    try:
        return datetime.fromisoformat(wert) if wert else None
    except (TypeError, ValueError):
        return None


def _themen(gegenstand: str) -> set[str]:
    g = gegenstand.strip().lower()
    themen = {t for t, geraete in THEMA_GERAETE.items() if g in {x.lower() for x in geraete}}
    return themen or set(GEGENSTAND_THEMEN.get(g, ()))


def _eintraege(blatt: dict, themen: set[str]) -> list[dict]:
    return [e for e in blatt.get("wissen", []) if set(e.get("tags") or ()) & themen]


def _eintrag(blatt: dict, eid: str) -> dict:
    return next((e for e in blatt.get("wissen", []) if e.get("id") == eid), {})


def _geraet(blatt: dict, name: str) -> dict | None:
    return next((a for a in blatt.get("ausstattung", [])
                 if a["name"].strip().lower() == name.strip().lower()), None)


def _offene_wartung(blatt: dict, wohnung: str) -> list[dict]:
    """Offene Reparatur- und Wartungsaufträge der Wohnung (kein zweiter Auftrag, §22)."""
    return [a for a in blatt.get("auftraege", [])
            if a.get("wohnung") == wohnung and a.get("offen") and a.get("art") != "housekeeping"]


def veraltet(blatt: dict) -> list[tuple[str, str]]:
    """W10: Einträge zu einem Gerät der Wohnung, die älter sind als die letzte abgeschlossene
    Wartung dort. Liefert (Eintrag, Grund)."""
    ergebnis = []
    namen = {a["name"].strip().lower() for a in blatt.get("ausstattung", [])}
    for e in blatt.get("wissen", []):
        rev = _zeit(e.get("revision"))
        if rev is None:
            continue
        geraete = {g.lower() for t in e.get("tags") or () for g in THEMA_GERAETE.get(t, ())}
        if not geraete & namen:
            continue
        wartungen = [(_zeit(a.get("fertig")), a) for a in blatt.get("auftraege", [])
                     if a.get("art") != "housekeeping" and not a.get("offen")]
        spaeter = sorted((z, a) for z, a in wartungen if z is not None and z > rev)
        if spaeter:
            z, a = spaeter[-1]
            ergebnis.append((e["id"], f"älter als die Wartung „{a['name']}“ vom {z:%d.%m.%Y}"))
    return ergebnis


def _res_sprache(k, res: str) -> tuple[str, str]:
    try:
        r = k.kalender.reservierung(res)
    except (KeyError, AttributeError):
        return "", "de"
    try:
        name = k.welt.wohnung(r.wohnung_id).name
    except (KeyError, AttributeError):
        name = r.wohnung_id
    return name, r.sprache if r.sprache in VORLAGE else "en"


def _frist(v) -> datetime:
    return v.eroeffnet_um + REVISION_FRIST


def _beantwortet(v, key: str) -> bool:
    return (v.wert("erledigt", key) == "ja" or bool(v.wert("antwort", key))
            or bool(v.wert("ergebnis", key)) or bool(v.wert("termin", key)))


def _code_bestaetigt(v) -> bool:
    return any(f == "code_bestaetigt" and w == "ja" for (f, _), w in v.stand.items())


# ---------- Ziele: was der Vorgang an Wissen will ----------

def _ziele(v, k) -> dict:
    """Alles, was Soll, Erledigt und Folgen brauchen, aus Stand und Faktenblatt."""
    blatt = _blatt(v)
    r = v.runde
    w = v.wohnung_ids[0] if v.wohnung_ids else ""
    z = {"revision": {}, "sperre": {}, "korrektur": {}, "inserat": [], "fragen": {},
         "liefertermin": {}, "auftrag": {}}

    for (fakt, gegenstand), wert in sorted(v.stand.items()):
        if fakt != "behauptung":
            continue
        b = _json(wert)
        grund = b.get("grund") or "widerspricht den Daten"
        if b.get("quelle") == "inserat":
            z["inserat"].append((gegenstand, b.get("aussage", ""), grund))
        elif b.get("res"):
            z["korrektur"].setdefault(b["res"], []).append((gegenstand, grund))
        geraet = _geraet(blatt, gegenstand)
        if geraet is None:
            continue
        for e in _eintraege(blatt, _themen(gegenstand)):
            z["revision"].setdefault(e["id"], (f"Auskunft zu {geraet['name']} falsch: {grund}", None))
        if geraet["status"] in KAPUTT:
            for a in _offene_wartung(blatt, w):
                z["auftrag"][gegenstand] = str(a["job"])
                if not a.get("geplant"):
                    z["liefertermin"][str(a["job"])] = a

    for eid, grund in veraltet(blatt):
        z["revision"].setdefault(eid, (f"Eintrag veraltet: {grund}", None))

    for (fakt, bezug), wert in sorted(v.stand.items()):
        if fakt != "konflikt":
            continue
        kf = _json(wert)
        e = _eintrag(blatt, bezug)
        code = bool((set(e.get("tags") or ()) | {str(kf.get("thema", "")).lower()}) & CODE_THEMEN)
        frage = f"lead_objektbetreuung/wissen_klaeren/{bezug}#{r}"
        z["fragen"][frage] = (bezug, kf, code)
        if e:
            z["revision"][bezug] = (f"Quellen widersprechen sich: {kf.get('vorschlag') or kf.get('thema', '')}",
                                    frage)

    for eid in z["revision"]:
        if not v.wert("wissen_korrigiert", eid):
            z["sperre"][eid] = "bis zur Revision"

    for (fakt, eid), wert in sorted(v.stand.items()):
        if fakt != "stoerung":
            continue
        try:
            hv = (k.vorgaenge or {}).get(int(wert))
        except (TypeError, ValueError):
            hv = None
        if hv is not None and hv.status == "offen":
            z["sperre"].setdefault(eid, f"während der Störung V{hv.id}")
    return z


def _sperr_key(eid: str, r: int) -> str:
    return f"objektbetreuung/wissen_sperren/{eid}#{r}"


def _revision_key(eid: str, r: int) -> str:
    return f"objektbetreuung/wissen/{eid}#{r}"


def _ueberbrueckung(blatt: dict, gegenstand: str) -> list[str]:
    """Funktionierende Geräte desselben Themas (z. B. Trockner statt Waschmaschine)."""
    geraete = {g.lower() for t in _themen(gegenstand) for g in THEMA_GERAETE.get(t, ())}
    return [a["name"] + (f" ({a['ort']})" if a.get("ort") else "")
            for a in blatt.get("ausstattung", [])
            if a["name"].lower() in geraete and a["name"].lower() != gegenstand.lower()
            and a["status"] == "operational"]


# ---------- Soll ----------

def soll(v, k) -> list[SollTicket]:
    r = v.runde
    blatt = _blatt(v)
    z = _ziele(v, k)
    out: list[SollTicket] = []

    # Korrektur an den Gast (eine Nachricht je Buchung)
    for res, punkte in z["korrektur"].items():
        wohnung, sprache = _res_sprache(k, res)
        teile = []
        for gegenstand, grund in punkte:
            if _geraet(blatt, gegenstand) is not None:
                tipp = ", ".join(_ueberbrueckung(blatt, gegenstand)) or TIPP_LEER[sprache]
                teile.append(VORLAGE[sprache].format(was=gegenstand, wohnung=wohnung,
                                                     grund=grund, tipp=tipp))
            else:
                teile.append(VORLAGE_REGEL[sprache].format(grund=grund))
        details = [("res", res), ("text", " ".join(teile))]
        auftraege = [z["auftrag"][g] for g, _ in punkte if g in z["auftrag"]]
        if auftraege:
            details.append(("auftrag", ",".join(auftraege)))
        out.append(SollTicket(
            schluessel=f"gaestekommunikation/korrektur/{res}#{r}", abteilung="gaestekommunikation",
            aktion="nachricht", ergebnis="Gast korrigieren: falsche Auskunft richtigstellen",
            endgueltig=True, details=tuple(details)))

    # Inserat-Korrektur
    if z["inserat"]:
        text = "; ".join(f"{g} „{a}“: {grund}" for g, a, grund in z["inserat"])
        out.append(SollTicket(
            schluessel=f"zentrale_planung/inserat_korrektur#{r}", abteilung="zentrale_planung",
            aktion="auftrag", ergebnis=f"Inserat korrigieren: {text}", frist=_frist(v),
            nachweis="ergebnis"))

    # Unklar, welche Quelle stimmt: Frage an den Lead (A14)
    for frage, (bezug, kf, code) in z["fragen"].items():
        ergebnis = (f"Klären, welche Quelle stimmt: {kf.get('quelle_a', '')} „{kf.get('zitat_a', '')}“ "
                    f"gegen {kf.get('quelle_b', '')} „{kf.get('zitat_b', '')}“")
        if kf.get("vorschlag"):
            ergebnis += f". Vorschlag: {kf['vorschlag']}"
        if code:
            ergebnis += ". Gültigen Code bestätigen (code_bestaetigt)"
        out.append(SollTicket(
            schluessel=frage, abteilung="lead_objektbetreuung", aktion="frage", ergebnis=ergebnis,
            frist=_frist(v), details=(("eintrag", bezug),),
            nachweis="code_bestaetigt" if code else "antwort"))

    # Revision und Sperre
    for eid, (grund, eltern) in z["revision"].items():
        titel = _eintrag(blatt, eid).get("titel") or eid
        out.append(SollTicket(
            schluessel=_revision_key(eid, r), abteilung="objektbetreuung", aktion="auftrag",
            ergebnis=f"Wissenseintrag „{titel}“ überarbeiten: {grund}", frist=_frist(v),
            eltern=eltern, startet="nach_erledigung" if eltern else "nach_ausfuehrung",
            details=(("eintrag", eid),), nachweis="wissen_korrigiert"))
    for eid, grund in z["sperre"].items():
        titel = _eintrag(blatt, eid).get("titel") or eid
        out.append(SollTicket(
            schluessel=_sperr_key(eid, r), abteilung="objektbetreuung", aktion="wissen_sperren",
            ergebnis=f"Wissenseintrag „{titel}“ für die KI sperren ({grund})", endgueltig=True,
            details=(("eintrag", eid),)))

    # Liefertermin klären (Auftrag ohne Datum; kein zweiter Auftrag)
    for job, a in z["liefertermin"].items():
        out.append(SollTicket(
            schluessel=f"objektbetreuung/liefertermin/{job}#{r}", abteilung="objektbetreuung",
            aktion="frage", ergebnis=f"Liefertermin klären: Auftrag „{a.get('name') or job}“ hat kein Datum",
            frist=_frist(v), details=(("auftrag", job),), nachweis="termin"))
    return out


def erledigt(v, k) -> set[str]:
    r = v.runde
    fertig: set[str] = set()
    z = _ziele(v, k)
    for eid in z["revision"]:
        key = _revision_key(eid, r)
        if v.wert("wissen_korrigiert", eid) or v.wert("erledigt", key) == "ja":
            fertig.add(key)
    for frage, (_, _, code) in z["fragen"].items():
        if _code_bestaetigt(v) if code else _beantwortet(v, frage):
            fertig.add(frage)
    for key in (f"zentrale_planung/inserat_korrektur#{r}",
                *(f"objektbetreuung/liefertermin/{j}#{r}" for j in z["liefertermin"])):
        if _beantwortet(v, key):
            fertig.add(key)
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("objektbetreuung/wissen/"):
        eid = schluessel[len("objektbetreuung/wissen/"):].rsplit("#", 1)[0]
        return [Meldung("wissen_korrigiert", text or "ja", eid)]
    if schluessel.startswith("objektbetreuung/liefertermin/") and text:
        return [Meldung("termin", text, schluessel)]
    if schluessel.startswith(("lead_objektbetreuung/wissen_klaeren/", "zentrale_planung/")) and text:
        return [Meldung("antwort", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    """Revision eintragen, Sperre lösen, wenn kein Grund mehr besteht (Gegenzug), und mit
    offenen Defekt-Vorgängen am selben Gerät verknüpfen (kein zweiter Auftrag)."""
    z = _ziele(v, k)
    wissen = getattr(k, "wissen", None)
    out: list[tuple[int, Meldung]] = []

    for (fakt, eid), text in v.stand.items():
        if fakt != "wissen_korrigiert" or wissen is None or text in ("", "ja"):
            continue
        marke = f"{GRUND_MARKE}{v.id}"
        try:
            if all(e["grund"] != marke for e in wissen.verlauf(eid)):
                wissen.revision(eid, text, marke, v.seit.get((fakt, eid)) or v.eroeffnet_um)
        except KeyError:
            pass

    for key, t in v.tickets.items():
        if t.soll.aktion != "wissen_sperren" or t.status != "erledigt":
            continue
        eid = t.soll.detail("eintrag")
        if eid in z["sperre"]:
            if v.wert("wissen_gesperrt", eid) != "ja":
                out.append((v.id, Meldung("wissen_gesperrt", "ja", eid)))
            continue
        if v.wert("wissen_gesperrt", eid) == "nein":
            continue
        if wissen is not None and not _anderer_sperrt(v, k, eid):
            wissen.entsperren(eid)
        out.append((v.id, Meldung("wissen_gesperrt", "nein", eid)))

    for gegenstand in z["auftrag"]:
        for o in (k.vorgaenge or {}).values():
            if (o.id != v.id and o.fallart == "defekt" and o.status == "offen"
                    and o.objekt.lower() == f"geraet:{gegenstand}".lower()
                    and set(o.wohnung_ids) & set(v.wohnung_ids) and o.id not in v.verknuepft):
                v.verknuepft.append(o.id)
                o.verknuepft.append(v.id)
    return out


def _anderer_sperrt(v, k, eid: str) -> bool:
    return any(o.id != v.id and o.fallart == "wissenskonflikt" and o.status == "offen"
               and o.wert("wissen_gesperrt", eid) == "ja" for o in (k.vorgaenge or {}).values())


def abgeschlossen(v, k) -> bool:
    """Fertig, wenn alles im Soll erledigt ist und dieser Vorgang nichts mehr sperrt."""
    z = _ziele(v, k)
    if z["sperre"]:
        return False
    return not any(v.wert("wissen_gesperrt", t.soll.detail("eintrag")) == "ja"
                   for t in v.tickets.values() if t.soll.aktion == "wissen_sperren"
                   and t.status == "erledigt")


# ---------- Quellen außerhalb des Workflows (Hooks für Vorlauf und Wächter) ----------

def _bald_belegt(kalender, w: str, jetzt: datetime) -> bool:
    if kalender.anwesend(w, jetzt) is not None:
        return True
    bis = jetzt.date() + timedelta(days=ABGLEICH_TAGE)
    return any(r.wohnung_id == w and r.aktiv and jetzt.date() <= r.anreise <= bis
               for r in kalender.reservierungen())


def _texte(wert):
    if isinstance(wert, str):
        yield wert
    elif isinstance(wert, dict):
        for x in wert.values():
            yield from _texte(x)
    elif isinstance(wert, (list, tuple)):
        for x in wert:
            yield from _texte(x)


def zitate_gueltig(konflikt: dict, kontext: dict) -> bool:
    """Spec §22 Quelle 3: zwei wörtliche Zitate aus dem (geschützten) Kontext."""
    texte = list(_texte(kontext))
    zitate = [str(konflikt.get("zitat_a") or "").strip(), str(konflikt.get("zitat_b") or "").strip()]
    return all(len(z) >= MIN_ZITAT and any(z in t for t in texte) for z in zitate)


def _hash(*teile) -> str:
    return hashlib.sha256(json.dumps(teile, sort_keys=True, default=str,
                                     ensure_ascii=False).encode()).hexdigest()[:10]


def abgleich_kontext(p, w: str, jetzt: datetime) -> dict:
    """Kontext für Stufe 5: Faktenblatt der Wohnung und ihre Betriebsnotiz, geschützt (§21)."""
    from pipeline import fakten
    from pipeline.geheim import schutz

    probe = Vorgang(id=0, fallart="wissenskonflikt", symptom=None, wohnung_ids=[w],
                    haus_id=p.welt.wohnung(w).haus, eroeffnet_um=jetzt)
    blatt = fakten.abrufen(probe, p._kontext())
    roh = (getattr(p.welt, "_wohnung_roh", None) or {}).get(w, {})
    notiz = (roh.get("operationalInfo") or {}).get("notes") or ""
    return {"wohnung": w, "faktenblatt": blatt, "notiz": schutz(notiz) if notiz else ""}


def abgleich(p, jetzt: datetime) -> list[Signal]:
    """Stufe 5 (Spec §22 Quelle 3): je Wohnung mit Anwesenheit oder Anreise in 7 Tagen
    `p.ki.pruefen`; gültige Konflikte werden Signale (Fakt `konflikt`), ungültige `IGNORIERT`.
    Gedacht für den Vorlauf (KERN-BEDARF); je Stand des Kontexts höchstens ein KI-Aufruf."""
    signale: list[Signal] = []
    for w in sorted(getattr(p.welt, "wohnungen", {}) or {}):
        if not _bald_belegt(p.kalender, w, jetzt):
            continue
        kontext = abgleich_kontext(p, w, jetzt)
        merker = f"wissen_abgleich-{w}-{_hash(kontext)}"
        if merker in p.verarbeitet:
            continue
        p.verarbeitet.add(merker)
        for kf in p.ki.pruefen(kontext) or []:
            if not zitate_gueltig(kf, kontext):
                p.protokoll.schreiben("IGNORIERT", f"Abgleich {w}: Konflikt „{kf.get('thema', '')}“ "
                                                   "ohne zwei gültige Zitate, verworfen")
                continue
            ids = {e.get("id") for e in kontext["faktenblatt"].get("wissen", [])}
            bezug = next((q for q in (kf.get("quelle_b"), kf.get("quelle_a")) if q in ids),
                         str(kf.get("thema") or "abgleich"))
            wert = json.dumps({f: kf.get(f) for f in ("quelle_a", "zitat_a", "quelle_b", "zitat_b",
                                                      "thema", "vorschlag", "sicher")},
                              sort_keys=True, ensure_ascii=False)
            signale.append(Signal(
                id=f"waechter-wissen_abgleich-{w}-{_hash(wert)}", zeit=jetzt, quelle="waechter",
                absender="Abgleich", rolle="gemini", wohnung_id=w,
                text=f"Abgleich: {kf.get('thema', '')}",
                vorverstanden=Verstaendnis(klar=True, fallart="wissenskonflikt", wohnung_ids=[w],
                                           meldungen=[Meldung("konflikt", wert, bezug)])))
    return signale


def stoerungen(p, jetzt: datetime) -> list[Signal]:
    """Wächter-Regel: offener Haus-Vorgang → Einträge zu seinem Thema sperren (Fakt `stoerung`);
    ist er nicht mehr offen, ein Signal an den Wissenskonflikt, damit er neu rechnet und entsperrt."""
    signale: list[Signal] = []
    for hv in sorted(p.vorgaenge.values(), key=lambda o: o.id):
        if hv.umfang != "haus" or not hv.symptom:
            continue
        themen = {t for t, sym in THEMA_SYMPTOME.items() if hv.symptom in sym}
        if not themen:
            continue
        eintraege: dict[str, list[str]] = {}
        for w in p.welt.im_haus(hv.haus_id):
            for e in p.welt.wissen_fuer(w):
                if set(e.get("tags") or ()) & themen:
                    liste = eintraege.setdefault(e["id"], [])
                    if w not in liste:
                        liste.append(w)
        for eid, ws in eintraege.items():
            sid = f"waechter-wissen_stoerung-{hv.id}-{eid}"
            if hv.status == "offen":
                signale.append(Signal(
                    id=sid, zeit=hv.eroeffnet_um, quelle="waechter", absender="Wächter",
                    rolle="system", wohnung_id=None, text=f"Störung V{hv.id}: Auskunft sperren",
                    vorverstanden=Verstaendnis(klar=True, fallart="wissenskonflikt",
                                               wohnung_ids=ws,
                                               meldungen=[Meldung("stoerung", str(hv.id), eid)])))
                continue
            ziel = next((o for o in p.vorgaenge.values() if o.fallart == "wissenskonflikt"
                         and o.wert("stoerung", eid) == str(hv.id)), None)
            if ziel is None or sid not in p.verarbeitet:
                continue
            signale.append(Signal(
                id=f"{sid}-ende", zeit=jetzt, quelle="waechter", absender="Wächter",
                rolle="system", wohnung_id=ws[0], vorgang_id=ziel.id,
                text=f"Störung V{hv.id} beendet: Auskunft freigeben",
                vorverstanden=Verstaendnis(klar=True, fallart="wissenskonflikt", wohnung_ids=ws,
                                           meldungen=[Meldung("stoerung_ende", str(hv.id), eid)])))
    return signale
