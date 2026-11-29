"""Workflow „Defekt in der Wohnung“ (Spec §6.1, §3.8, §3.9; HOW_WE_WORK §7, §10).

Das Soll hängt nur vom gewählten Weg, vom Stand, von der Dringlichkeit und von den
Daten ab. Die Uhrzeit wirkt nur über Meldungen `frist_abgelaufen` (R17).
"""
from __future__ import annotations

from datetime import timedelta

from pipeline import regeln
from pipeline.dringlichkeit import frist_fuer, kauf_frist, zuschlag_faellig
from pipeline.modell import BEZUG_STANDARD, Meldung, SollTicket, wer
from pipeline.workflows import gast_info, selbsthilfe, storno

QUELLE = "HOW_WE_WORK §7, §10; Spec §6.1"
FAKTEN: set[str] = (set(BEZUG_STANDARD) - {"gebaeude_behoben", "umfang_bestaetigt"}) | {
    # V9, für Nachweise (R10 neu) und gestufte Lösung (R40)
    "gutschrift_beleg", "symptom_beendet", "funktion_ok", "nachweis", "gast_bestaetigt",
    "termin_gebucht", "umzug_pruefen",
}

# Rollen, die eine Rückfrage bei Widerspruch bekommen (R14)
ABTEILUNGEN = frozenset({"handwerker", "lager", "reinigung", "objektbetreuung", "hausverwaltung",
                         "gaestekommunikation", "gaesteservice", "zentrale_planung", "finanzen"})
# Wer mit `defekt=nein` den Auftrag erledigt (Brief T9, R40)
BEHEBT = frozenset({"handwerker", "reinigung", "mensch", "objektbetreuung", "hausverwaltung", "scan"})
FRAGEN = ("objektbetreuung/zutritt#", "objektbetreuung/eigentuemer_anruf#")
# Defekte, die die Objektbetreuung selbst vor Ort behebt, ohne Handwerker (Spec §17.10:
# Rauchmelder ersetzen, Nachweis Foto).
VOR_ORT = frozenset({"rauchmelder"})
AUFTRAEGE = ("handwerker/auftrag#", "reinigung/behebung#", "objektbetreuung/behebung#", "objektbetreuung/ersatz/")


# ---------- Hilfen ----------

def _objekt(v) -> str:
    """Bezug von `defekt` (R33): das Objekt, wenn der Vorgang eins hat, sonst die Wohnung."""
    return v.objekt if v.objekt and v.objekt != "wohnung" else v.wohnung_ids[0]


def _weg(v) -> str:
    return v.wert("weg") or (v.weg.name if v.weg else "reparatur_jetzt")


def _res(v, k):
    d = v.dringlichkeit
    if d is None or d.reservierung_id is None:
        return None
    return k.kalender.reservierung(d.reservierung_id)


def _ausweich(v) -> str | None:
    return v.dringlichkeit.ausweich_id if v.dringlichkeit else None


def _ja(v) -> str | None:
    a = _ausweich(v)
    return v.wert("umzug_zustimmung", a) if a else None


def _info(v, k, res, code, frist, stand=None, **werte) -> SollTicket:
    # Stufe 4 (T40): mit der KI des Kerns; fehlt sie oder scheitert sie, gilt die Vorlage.
    werte.setdefault("ki", getattr(k, "ki", None))
    return gast_info.ticket(v, res, code, frist, stand, welt=k.welt, **werte)


def _info_frist(v):
    return v.stufe_seit + timedelta(minutes=15) if v.stufe_seit else None


def _zahl(wert: str | None) -> float | None:
    try:
        return float(wert) if wert not in (None, "") else None
    except ValueError:
        return None


def _kosten_ueber_limit(v) -> bool:
    kosten, limit = _zahl(v.wert("kosten_eur")), _zahl(v.wert("eigentuemer_limit_eur"))
    return kosten is not None and limit is not None and kosten > limit


def _notfall(v) -> bool:
    """§3.8 Notfallregel: dringend und Eigentümer nicht erreichbar."""
    d = v.dringlichkeit
    return d is not None and d.reparatur == "dringend" and v.wert("eigentuemer_erreichbar") == "nein"


def _widerspruch_tickets(v) -> dict[str, SollTicket]:
    """R14: Rückfrage an die Abteilung bei Widerspruch gleichen Rangs."""
    tickets: dict[str, SollTicket] = {}
    for bleibt, abgelehnt in v.widersprueche:
        if bleibt.rolle not in ABTEILUNGEN:
            continue
        bezug = f"/{bleibt.bezug}" if bleibt.bezug else ""
        key = f"{bleibt.rolle}/klaerung/{bleibt.fakt}{bezug}#{v.runde}"
        tickets[key] = SollTicket(
            schluessel=key, abteilung=bleibt.rolle, aktion="frage",
            ergebnis=(f"Widerspruch klären: {bleibt.absender} meldet {bleibt.wert}, "
                      f"{abgelehnt.absender} meldet {abgelehnt.wert}. Richtigen Wert eintragen."),
            nachweis="antwort")
    return tickets


# ---------- Soll ----------

def soll(v, k) -> list[SollTicket]:
    r = v.runde
    w = v.wohnung_ids[0]
    obj = _objekt(v)
    d = v.dringlichkeit
    res = _res(v, k)
    A = _ausweich(v)
    ja = _ja(v)
    weg = _weg(v)
    stadt = k.welt.wohnung(w).stadt
    out: list[SollTicket] = []

    # 0. Ursache extern: nur Gast-Information und Nachfassen beim Zuständigen.
    if weg == "extern" and v.wert("defekt", obj) != "nein":
        if res is not None:
            dauer = v.wert("dauer_bis") or "noch offen"
            code = "haus_stoerung" if v.ursache is not None else "extern_stoerung"
            out.append(_info(v, k, res, code, _info_frist(v), {"dauer": dauer}, dauer=dauer))
        if v.wert("ursache_extern") in ("hausverwaltung", "eigentuemer"):
            out.append(SollTicket(
                schluessel=f"objektbetreuung/verfolgen#{r}", abteilung="objektbetreuung",
                aktion="auftrag",
                ergebnis="Beim Zuständigen nachfassen und die erwartete Dauer eintragen",
                nachweis="dauer_bis"))
        return out

    # 1. Behoben.
    if v.wert("defekt", obj) == "nein":
        if res is not None:
            out.append(_info(v, k, res, "behoben", _info_frist(v)))
        out += selbsthilfe.tickets(v, k)
        if weg in ("storno", "entschaedigen"):
            out += storno.tickets(v, k)
        return out

    seit_defekt = v.seit.get(("defekt", obj)) or v.stufe_seit or v.eroeffnet_um

    # R14: Rückfragen bei Widerspruch, ab hier.
    out += _widerspruch_tickets(v).values()

    # 2. Umzug.
    angebot_offen = False
    if weg == "umzug" and A is not None and res is not None:
        if ja != "nein":
            out.append(SollTicket(
                schluessel=f"zentrale_planung/hold#{r}", abteilung="zentrale_planung",
                aktion="hold", ergebnis=f"{k.welt.wohnung(A).name} für den Umzug blockieren",
                details=(("wohnung", A), ("von", seit_defekt.date().isoformat()),
                         ("bis", res.abreise.isoformat())),
                nachweis="umbuchung"))
        if ja is None:
            angebot_offen = True
            angebot = f"gaestekommunikation/angebot/{res.id}#{r}"
            text = gast_info.text("angebot", res.sprache,
                                  wohnung=k.welt.wohnung(w).name, ausweich=k.welt.wohnung(A).name)
            out.append(SollTicket(
                schluessel=angebot, abteilung="gaestekommunikation", aktion="angebot",
                ergebnis="Dem Gast den Umzug anbieten", frist=seit_defekt + timedelta(minutes=30),
                endgueltig=True, details=(("res", res.id), ("text", text))))
            if v.wert("frist_abgelaufen", angebot) == "ja":
                out.append(SollTicket(
                    schluessel=f"gaestekommunikation/nachfassen/{res.id}#{r}",
                    abteilung="gaestekommunikation", aktion="auftrag",
                    ergebnis="Gast anrufen und Antwort zum Umzug einholen",
                    nachweis="umzug_zustimmung"))
        if ja == "ja":
            reinigung = k.welt.reinigung(stadt)
            bezug_seit = v.seit.get(("umzug_zustimmung", A)) or seit_defekt
            out.append(SollTicket(
                schluessel=f"reinigung/bezugscheck#{r}", abteilung="reinigung", aktion="auftrag",
                ergebnis=f"{k.welt.wohnung(A).name} bezugsfertig machen und per Scan bestätigen",
                frist=bezug_seit + timedelta(hours=2),
                details=(("an", reinigung["name"] if reinigung else ""), ("wohnung", A)),
                nachweis="bezugsfertig"))
            out.append(SollTicket(
                schluessel=f"zentrale_planung/umbuchung#{r}", abteilung="zentrale_planung",
                aktion="umbuchung", ergebnis=f"Buchung nach {k.welt.wohnung(A).name} umbuchen",
                eltern=f"reinigung/bezugscheck#{r}", startet="nach_erledigung", endgueltig=True,
                details=(("res", res.id), ("nach", A))))
            if v.wert("umzug_pruefen") == "ja":
                out.append(SollTicket(
                    schluessel=f"zentrale_planung/codes#{r}", abteilung="zentrale_planung",
                    aktion="code_umziehen",
                    ergebnis=f"Zugangscodes für {k.welt.wohnung(A).name} aktivieren",
                    eltern=f"zentrale_planung/umbuchung#{r}", startet="nach_erledigung", endgueltig=True,
                    details=(("res", res.id), ("nach", A))))
        if v.ursache is not None:
            if not angebot_offen and ja == "ja":
                out.append(_info(v, k, res, "umzug_geplant", _info_frist(v), {"ausweich": A}))
            return out

    # 3. Sperren vor dem Auftrag.
    sperre: SollTicket | None = None
    ueber_limit = _kosten_ueber_limit(v) and v.wert("eigentuemer_zustimmung") != "ja"
    if res is not None and v.wert("zutritt", res.id) == "nein":
        sperre = SollTicket(
            schluessel=f"objektbetreuung/zutritt#{r}", abteilung="objektbetreuung",
            aktion="frage",
            ergebnis="Gast verweigert den Zutritt: Termin für den Handwerker mit dem Gast klären "
                     "und eintragen",
            nachweis="antwort")
    elif ueber_limit and not _notfall(v):
        sperre = SollTicket(
            schluessel=f"objektbetreuung/eigentuemer_anruf#{r}", abteilung="objektbetreuung",
            aktion="frage",
            ergebnis=(f"Eigentümer anrufen: Zustimmung für Reparatur über {v.wert('kosten_eur')} € "
                      "einholen und Ergebnis eintragen"),
            nachweis="antwort")

    # 3a. Storno-Angebot und Rückfrage laufen parallel.
    if weg in ("storno", "entschaedigen"):
        out += storno.tickets(v, k)
    out += selbsthilfe.rueckfrage(v, k)

    if sperre is not None:
        out.append(sperre)
        # R13a: einzige Gastnachricht ist „wir klären“ (nicht neben einem Storno-Angebot).
        if res is not None and weg not in ("storno", "entschaedigen"):
            out.append(_info(v, k, res, "wir_klaeren", _info_frist(v)))
        return out

    # 4. Auftrag.
    ab = res.abreise if res is not None else v.stufe_seit.date()
    frist = frist_fuer(d.reparatur, v.stufe_seit, k.kalender.naechste_anreise(w, ab))
    auftrag_key: str | None = None
    termin_frist = None

    T = v.wert("teil_noetig")
    lager = v.wert("teil_im_lager", T) if T else None
    gekauft = v.wert("teil_gekauft", T) if T else None
    verbaut = v.wert("teil_verbaut", T) if T else None
    anfrage = f"lager/anfrage/{T}#{r}"
    anfrage_abgelaufen = bool(T) and v.wert("frist_abgelaufen", anfrage) == "ja"
    kaufen = bool(T) and (lager == "nein" or (lager is None and anfrage_abgelaufen) or gekauft == "ja")
    entnehmen = bool(T) and lager == "ja" and verbaut != "ja"
    zurueck = entnehmen and gekauft == "ja"

    # Regionales Lager für direkten Geräte-Ersatz vor Ort (z. B. Fernseher): Entnahme statt Handwerker/Kauf (0 €).
    ersatz_entnahme_key = f"lager/entnahme/{T}#{r}" if T else ""
    lager_obj = getattr(k, "lager", None)
    direkt_lager = (
        bool(T)
        and v.symptom == "geraet_defekt"
        and lager != "nein"
        and (
            (lager_obj is not None and lager_obj.bestand(T) > 0)
            or ersatz_entnahme_key in v.tickets
            or lager == "ja"
        )
    )

    ersatz_teil = None
    if direkt_lager and T:
        auftrag_key = f"objektbetreuung/ersatz/{T}#{r}"
        ersatz_teil = T
        # Ersatz liegt im regionalen Lager: Field Ops bringt ihn noch heute (spätestens in 4 Std.), nicht erst
        # zur Reparatur-Frist.
        frist = min(frist, v.stufe_seit + timedelta(hours=4)) if v.stufe_seit else frist
        termin_frist = frist
        out.append(SollTicket(
            schluessel=auftrag_key, abteilung="objektbetreuung", aktion="auftrag",
            ergebnis=f"Ersatz bringen: {T} aus Lager ({stadt}) nach {k.welt.wohnung(w).name} liefern",
            frist=frist,
            details=(("symptom", v.symptom or ""), ("teil", T), ("lager_region", stadt)),
            nachweis="defekt", vor_ort=True))
        out.append(SollTicket(
            schluessel=ersatz_entnahme_key, abteilung="lager", aktion="lagerentnahme",
            ergebnis=f"{T} aus Lager ({stadt}) entnehmen (Bestand -1, kein Kauf · 0 €)",
            eltern=auftrag_key, endgueltig=True,
            details=(("teil", T), ("region", stadt))))
        T = None
    elif wer(v.symptom) == "reinigung":
        reinigung = k.welt.reinigung(stadt)
        auftrag_key = f"reinigung/behebung#{r}"
        termin_frist = frist
        out.append(SollTicket(
            schluessel=auftrag_key, abteilung="reinigung", aktion="auftrag",
            ergebnis=f"{v.symptom} beheben und `defekt=nein` melden", frist=frist,
            details=(("an", reinigung["name"] if reinigung else ""), ("symptom", v.symptom or "")),
            nachweis="defekt"))
        T = None   # keine Teile-Tickets
    elif v.symptom in VOR_ORT:
        auftrag_key = f"objektbetreuung/behebung#{r}"
        termin_frist = frist
        out.append(SollTicket(
            schluessel=auftrag_key, abteilung="objektbetreuung", aktion="auftrag",
            ergebnis=(f"{v.symptom} in {k.welt.wohnung(w).name} vor Ort beheben, "
                      f"Nachweis ({regeln.NACHWEIS.get(v.symptom, 'foto')}) und `defekt=nein` melden"),
            frist=frist, details=(("symptom", v.symptom or ""),), nachweis="defekt", vor_ort=True))
        T = None
    else:
        gewerk = regeln.GEWERK.get(v.symptom or "", "objektbetreuung")
        betrieb = k.welt.dienstleister(stadt, gewerk, v.stufe_seit)
        if betrieb is None:
            out.append(SollTicket(
                schluessel=f"objektbetreuung/dienstleister_finden/{gewerk}#{r}",
                abteilung="objektbetreuung", aktion="auftrag",
                ergebnis=f"Betrieb für {gewerk} in {stadt} finden und beauftragen", frist=frist,
                nachweis="erledigt"))
            T = None
        else:
            auftrag_key = f"handwerker/auftrag#{r}"
            termin_frist = frist
            kosten = _zahl(v.wert("kosten_eur"))
            betrag = kosten if kosten is not None else float(k.preise["anfahrt"])
            if zuschlag_faellig(d.reparatur, v.stufe_seit):
                betrag += float(k.preise["zuschlag"])
            details: tuple[tuple[str, str], ...] = (("an", betrieb["name"]),
                                                    ("symptom", v.symptom or ""))
            notfall = _kosten_ueber_limit(v) and v.wert("eigentuemer_zustimmung") != "ja"
            if notfall:
                details += (("freigabe", "leitung"),)
            if entnehmen:
                details += (("teil", "aus Lager"),)
            out.append(SollTicket(
                schluessel=auftrag_key, abteilung="handwerker", aktion="auftrag",
                ergebnis=f"{v.symptom} in {k.welt.wohnung(w).name} beheben und `defekt=nein` melden",
                frist=frist, betrag_eur=betrag, details=details, nachweis="defekt"))
            if notfall:
                out.append(SollTicket(
                    schluessel=f"objektbetreuung/eigentuemer_info#{r}", abteilung="objektbetreuung",
                    aktion="auftrag", ergebnis="Eigentümer nachträglich informieren",
                    nachweis="erledigt"))
            out.append(SollTicket(
                schluessel=f"finanzen/obligo#{r}", abteilung="finanzen", aktion="buchung",
                ergebnis="Obligo für den Auftrag buchen", eltern=auftrag_key, betrag_eur=betrag,
                endgueltig=True, details=(("buchungsart", "obligo"),)))
            if v.wert("termin_gebucht") == "ja":
                out.append(SollTicket(
                    schluessel=f"handwerker/termin#{r}", abteilung="handwerker", aktion="termin",
                    ergebnis=f"Kalendertermin {betrieb['name']} ({k.welt.wohnung(w).name}, bis {frist:%d.%m. %H:%M})",
                    eltern=auftrag_key, frist=frist,
                    details=(("an", betrieb["name"]), ("kalender", "handwerker"))))

    # 5. Teil.
    if T:
        p = k.preise.get(T)
        kauf = f"handwerker/teilkauf/{T}#{r}"
        entschieden = _zahl(v.wert("betrag_entschieden", kauf))
        preis = entschieden if entschieden is not None else (float(p) if p is not None else None)
        offen = preis is None
        if lager is None:
            dauer = timedelta(minutes=20) if d.reparatur == "dringend" else timedelta(hours=2)
            seit_teil = v.seit.get(("teil_noetig", "")) or v.stufe_seit
            out.append(SollTicket(
                schluessel=anfrage, abteilung="lager", aktion="lageranfrage",
                ergebnis=f"Melden, ob {T} im Lager ist", frist=seit_teil + dauer,
                details=(("teil", T),), nachweis="teil_im_lager"))
        if kaufen:
            kauf_details: tuple[tuple[str, str], ...] = (("teil", T),)
            if zurueck:
                kauf_details += (("hinweis", "geht zurück"),)
            out.append(SollTicket(
                schluessel=kauf, abteilung="handwerker", aktion="teilkauf",
                ergebnis=f"{T} kaufen", eltern=auftrag_key, betrag_eur=preis, betrag_offen=offen,
                frist=_kauf_frist(v, k), teuer=True, details=kauf_details, nachweis="teil_verbaut"))
            if preis is not None:
                out.append(SollTicket(
                    schluessel=f"finanzen/ausgabe/{T}#{r}", abteilung="finanzen", aktion="buchung",
                    ergebnis=f"Ausgabe für {T} buchen", eltern=kauf, betrag_eur=preis,
                    endgueltig=True, details=(("buchungsart", "ausgabe"),)))
        if entnehmen:
            entnahme = f"lager/entnahme/{T}#{r}"
            out.append(SollTicket(
                schluessel=entnahme, abteilung="lager", aktion="lagerentnahme",
                ergebnis=f"{T} aus dem Lager an den Handwerker geben", eltern=auftrag_key,
                endgueltig=True, details=(("teil", T),)))
            if preis is not None:
                out.append(SollTicket(
                    schluessel=f"finanzen/verrechnung/{T}#{r}", abteilung="finanzen", aktion="buchung",
                    ergebnis=f"Lagerteil {T} verrechnen", eltern=entnahme, betrag_eur=preis,
                    endgueltig=True, details=(("buchungsart", "verrechnung"),)))
        if zurueck and kaufen:
            rueckgabe = f"handwerker/rueckgabe/{T}#{r}"
            out.append(SollTicket(
                schluessel=rueckgabe, abteilung="handwerker", aktion="rueckgabe",
                ergebnis=f"{T} an den Lieferanten zurückgeben, Beleg der Gutschrift melden",
                eltern=kauf, details=(("teil", T),), nachweis="gutschrift_beleg"))
            if preis is not None and preis > 0:
                out.append(SollTicket(
                    schluessel=f"finanzen/gutschrift/{T}#{r}", abteilung="finanzen", aktion="buchung",
                    ergebnis=f"Gutschrift für {T} buchen", eltern=rueckgabe, startet="nach_erledigung",
                    betrag_eur=-preis, endgueltig=True,
                    details=(("buchungsart", "gutschrift"), ("bezug_ticket", f"finanzen/ausgabe/{T}#{r}"))))

    # 6. Gast-Information.
    if res is not None and not angebot_offen and weg not in ("storno", "entschaedigen"):
        frist6 = _info_frist(v)
        tipp = v.wert("ueberbrueckung")
        if ja == "ja":
            out.append(_info(v, k, res, "umzug_geplant", frist6, {"ausweich": A}))
        elif weg == "reparatur_spaeter" and tipp:
            out.append(_info(v, k, res, "ueberbrueckung", frist6, tipp=tipp))
        elif any(key.startswith("gaestekommunikation/angebot/") and key.endswith(f"#{r}")
                 for key in v.tickets):
            out.append(_info(v, k, res, "umzug_abgesagt", frist6))
        elif auftrag_key is None:
            out.append(_info(v, k, res, "wir_klaeren", frist6))
        else:
            termin = f"{termin_frist:%d.%m. %H:%M}"
            if ersatz_teil:
                out.append(_info(v, k, res, "ersatz_kommt", frist6,
                                 {"termin": termin_frist.isoformat()}, termin=termin, teil=ersatz_teil))
            else:
                out.append(_info(v, k, res, "handwerker_kommt", frist6,
                                 {"termin": termin_frist.isoformat()}, termin=termin))
    return out


# ---------- Erledigt, Meldungen, Folgen ----------

def _status(v, key: str) -> str | None:
    t = v.tickets.get(key)
    return t.status if t is not None else None


def erledigt(v, k) -> set[str]:
    r = v.runde
    obj = _objekt(v)
    res = _res(v, k)
    A = _ausweich(v)
    fertig: set[str] = set()

    if res is not None and _ja(v) is not None:
        fertig.add(f"gaestekommunikation/angebot/{res.id}#{r}")
    if A and v.wert("bezugsfertig", A) == "ja":
        fertig.add(f"reinigung/bezugscheck#{r}")
    if _status(v, f"zentrale_planung/umbuchung#{r}") == "erledigt":
        fertig.add(f"zentrale_planung/hold#{r}")

    T = v.wert("teil_noetig")
    if T:
        if v.wert("teil_im_lager", T) is not None:
            fertig.add(f"lager/anfrage/{T}#{r}")
        rueckgabe = f"handwerker/rueckgabe/{T}#{r}"
        if v.wert("teil_verbaut", T) == "ja" or _status(v, rueckgabe) == "erledigt":
            fertig.add(f"handwerker/teilkauf/{T}#{r}")
        if v.wert("gutschrift_beleg", rueckgabe):
            fertig.add(rueckgabe)

    eintrag = v.geltend.get(("defekt", obj))
    if eintrag is not None and eintrag.wert == "nein" and eintrag.rolle in BEHEBT:
        fertig |= {f"{a}{r}" for a in AUFTRAEGE if a.endswith("#")}
        fertig |= {k for k in v.tickets if k.startswith(AUFTRAEGE) and k.endswith(f"#{r}")}
        fertig.add(f"handwerker/termin#{r}")

    for (fakt, bezug), wert in v.stand.items():
        if bezug and ((fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")):
            fertig.add(bezug)

    # R14: Rückfrage erledigt, sobald der Widerspruch aufgelöst ist.
    offen = set(_widerspruch_tickets(v))
    for key in v.tickets:
        if "/klaerung/" in key and key.endswith(f"#{r}") and key not in offen:
            fertig.add(key)

    # R36: gesendete Gast-Informationen bleiben erledigt, auch wenn eine neue Version kommt.
    for key, t in v.tickets.items():
        if key.startswith("gaestekommunikation/info/") and t.status in ("ausgefuehrt", "erledigt"):
            fertig.add(key)

    return fertig | storno.erledigt(v, k) | selbsthilfe.erledigt(v, k)


def _ist_frage(v, schluessel: str) -> bool:
    t = v.tickets.get(schluessel)
    if t is not None:
        return t.soll.aktion == "frage"
    return schluessel.startswith(FRAGEN) or "/klaerung/" in schluessel


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith(AUFTRAEGE):
        return [Meldung("defekt", "nein", _objekt(v))]
    if _ist_frage(v, schluessel):
        return [Meldung("antwort", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    out: list[tuple[int, Meldung]] = []
    res = _res(v, k)
    if (res is not None and _status(v, f"zentrale_planung/umbuchung#{v.runde}") == "erledigt"
            and v.wert("umgezogen", res.id) is None):
        out.append((v.id, Meldung("umgezogen", "ja", res.id)))
    return out + storno.folgen(v, k)


def folgevorgaenge(v, k) -> list[dict]:
    return storno.folgevorgaenge(v, k)


def folgeaufgaben(v, k):
    return selbsthilfe.folgeaufgaben(v, k)


def abgeschlossen(v, k) -> bool:
    return v.wert("defekt", _objekt(v)) == "nein"


def _kauf_frist(v, k):
    """K3/T39: Teilkauf bis Ladenschluss am Tag der Meldung `teil_noetig` (§31);
    ohne offenen Laden keine Frist (die Lagerentnahme bleibt der Weg)."""
    w = v.wohnung_ids[0] if v.wohnung_ids else None
    if w is None or w not in k.welt.wohnungen:
        return None
    seit = v.seit.get(("teil_noetig", "")) or v.stufe_seit
    return kauf_frist(seit, k.welt.wohnung(w).land) if seit is not None else None
