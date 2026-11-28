"""Task 28: Informationsweitergabe (Spec §20, §21). Alles auf der Miniwelt."""
from pipeline import eingang, geheim, praedikat
from pipeline.kern import bauen
from pipeline.welt import IMMER
from pipeline.workflows import information
from tests.conftest import (K1, MAIL1, MAIL2, N1, R1, R4, R5, R7, R8, R9, R12, R13, R15, R19,
                            t)


def neu(start):
    return bauen("mini", t(start), stufe2=False)


def _mail(p, mail_id: str) -> dict:
    return next(m for m in p.welt.mails if m["id"] == mail_id)


def mail(p, zeit, mail_id, gilt_fuer):
    """Mail der Miniwelt als Signal; `verstanden` ersetzt Stufe 0. Der Code der Mail kommt
    in den Tresor wie im Kern-Haken (KERN-BEDARF, `information.code_ablegen`)."""
    m = _mail(p, mail_id)
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), "hausverwaltung", m["from"]["name"],
                          f"{m['subject']}\n{m['body']}", p.welt,
                          verstanden={"gilt_fuer": gilt_fuer}, quelle="mail")
    zeilen = p.einliefern(s)
    information.code_ablegen(s.text, s.vorverstanden.gilt_fuer, p.tresor)
    return zeilen


def info_vorgang(p):
    vs = [v for v in p.vorgaenge.values() if v.fallart == "information"]
    assert len(vs) == 1
    return vs[0]


def info_res(v, art) -> set[str]:
    praefix = "gaestekommunikation/info/"
    return {key[len(praefix):].split("/")[0] for key in v.tickets
            if key.startswith(praefix) and f"/{art}#" in key}


def code_wechsel(p):
    haus = p.welt.wohnung(N1).haus
    return {"ebene": "haus", "id": haus, "von": "2026-12-01T00:00", "art": "code_wechsel"}


def test_codewechsel_erreicht_alle_aufenthalte():
    p = neu("2026-11-28T10:00")
    mail(p, "2026-11-28T10:00", MAIL2, code_wechsel(p))
    v = info_vorgang(p)
    betroffen = info_res(v, "code_wechsel")
    assert {R8, R19} <= betroffen
    assert R9 not in betroffen
    # Versendet, mit Platzhalter für den neuen Code, nie mit dem Wert
    key = information.code_schluessel(code_wechsel(p))
    for res in (R8, R19):
        texte = [n["text"] for n in p.aw.gast_nachrichten[res]]
        assert any(f"{{geheim:{key}}}" in x for x in texte)
    # Frist: Geltungsbeginn − 2 Std.
    t8 = next(tk for k, tk in v.tickets.items() if k.startswith(f"gaestekommunikation/info/{R8}/"))
    assert t8.soll.frist == t("2026-11-30T22:00")
    assert t8.status == "erledigt"


def test_codewechsel_zweimal_nichts_doppelt():
    p = neu("2026-11-28T10:00")
    mail(p, "2026-11-28T10:00", MAIL2, code_wechsel(p))
    vorher = sum(len(x) for x in p.aw.gast_nachrichten.values())
    v = info_vorgang(p)
    p.durchrechnen(v, t("2026-11-28T10:05"))
    assert sum(len(x) for x in p.aw.gast_nachrichten.values()) == vorher


def test_guide_traegt_gueltigen_code():
    p = neu("2026-11-28T10:00")
    gf = code_wechsel(p)
    mail(p, "2026-11-28T10:00", MAIL2, gf)
    key = information.code_schluessel(gf)
    alt = f"haus:{gf['id']}:{IMMER}"
    assert p.tresor.hat(key) and p.tresor.token_von(key) != p.tresor.token_von(alt)
    p.vorspulen(t("2026-11-30T10:01"))
    guides = [n for n in p.aw.gast_nachrichten.get(R15, [])
              if n["ticket"] == f"automatik/guide/{R15}"]
    assert len(guides) == 1
    assert f"{{geheim:{key}}}" in guides[0]["text"]
    assert f"{{geheim:{alt}}}" not in guides[0]["text"]
    assert guides[0]["zeit"] == t("2026-11-30T10:00")


def test_code_ablegen_nur_eindeutig():
    tresor = geheim.Tresor()
    gf = {"ebene": "haus", "id": "h1", "von": "2026-12-01T00:00", "art": "code_wechsel"}
    assert information.code_ablegen("Ab 01.12.2026 00:00 gilt Code 1234#.", gf, tresor)
    assert tresor.hat(information.code_schluessel(gf))
    leer = geheim.Tresor()
    assert information.code_ablegen("Code 1234 oder 5678", gf, leer) is None
    assert information.code_ablegen("kein Code am 01.12.2026", gf, leer) is None
    assert information.code_ablegen("Code 1234", dict(gf, art="wartung"), leer) is None
    assert leer.schluessel() == []


def test_wissen_revision_mit_besitzer():
    p = neu("2026-11-28T10:00")
    mail(p, "2026-11-28T10:00", MAIL2, code_wechsel(p))
    v = info_vorgang(p)
    key = f"objektbetreuung/wissen/{K1}#1"
    assert key in v.tickets
    tk = v.tickets[key]
    assert tk.soll.abteilung == "objektbetreuung"
    assert tk.soll.detail("an") == p.welt.team("objektbetreuung", "Nordstadt")["name"]
    assert tk.soll.nachweis == "wissen_korrigiert"
    assert "{geheim:" in tk.soll.detail("neuer_text")
    # Nur Einträge zum Thema Zugang
    assert all(k == key for k in v.tickets if "/wissen/" in k)
    # Ohne Revision bleibt der Vorgang offen; mit Revision schließt er.
    assert v.status == "offen"
    p.vorspulen(t("2026-11-28T11:00"))
    p.erledigt(tk.id, "Eintrag überarbeitet", absender="Objektbetreuung")
    assert v.tickets[key].status == "erledigt"
    assert v.wert("wissen_korrigiert", K1)
    assert v.status == "erledigt"


def test_plz_stoerung_nur_betroffene():
    p = neu("2026-12-03T10:00")
    plz = p.welt.wohnung(p.kalender.reservierung(R1).wohnung_id).plz
    zeilen = mail(p, "2026-12-03T10:45", MAIL1,
                  {"ebene": "plz", "id": plz, "von": "2026-12-03T10:50",
                   "bis": "2026-12-03T13:00", "art": "stoerung"})
    v = info_vorgang(p)
    assert info_res(v, "stoerung") == {R1}
    for res in (R4, R5, R7, R12, R13):           # Guides der Automatik zählen hier nicht
        assert not [n for n in p.aw.gast_nachrichten.get(res, [])
                    if not (n["ticket"] or "").startswith("automatik/")]
    # Geltung beginnt in weniger als 2 Std.: sofort (Meldung + 15 Min.)
    tk = next(iter(v.tickets.values()))
    assert tk.soll.frist == t("2026-12-03T11:00")
    # PLZ ist kein Haus: kein Haus-Vorgang
    assert not [o for o in p.vorgaenge.values() if o.umfang == "haus"]
    assert zeilen


def test_wartung_vorab_info_an_anreise():
    p = neu("2026-11-27T18:00")
    haus = p.welt.wohnung(N1).haus
    mail(p, "2026-11-27T18:00", MAIL1,
         {"ebene": "haus", "id": haus, "von": "2026-11-28T08:00", "bis": "2026-11-28T16:00",
          "art": "wartung"})
    v = info_vorgang(p)
    hv = [o for o in p.vorgaenge.values() if o.umfang == "haus"]
    assert len(hv) == 1
    # R8 reist am 28.11. an und erfährt es vorab
    assert info_res(v, "wartung") == {R8}
    tk = next(tk for k, tk in v.tickets.items() if k.startswith(f"gaestekommunikation/info/{R8}/"))
    assert tk.soll.frist == t("2026-11-28T06:00")
    gesendet = p.aw.gast_nachrichten[R8]
    assert gesendet and all(n["zeit"] < t("2026-11-28T15:00") for n in gesendet)
    # R9 ist schon da: der Haus-Vorgang informiert, nicht doppelt
    assert len(p.aw.gast_nachrichten[R9]) == 1
    # Nach der Ankunft wird R8 Kind des Haus-Vorgangs, keine zweite Info vom Info-Vorgang
    p.vorspulen(t("2026-11-28T15:00"))
    p.einliefern(eingang.plan(t("2026-11-28T15:00"), "ankunft", p.welt, res=R8))
    assert [o for o in p.vorgaenge.values() if o.ursache == hv[0].id and o.geschichte == R8]
    assert len([n for n in p.aw.gast_nachrichten[R8]
                if (n["ticket"] or "").startswith(f"V{v.id}/")]) == 1


def test_code_nie_sichtbar():
    p = neu("2026-11-28T10:00")
    mail(p, "2026-11-28T10:00", MAIL2, code_wechsel(p))
    p.vorspulen(t("2026-12-01T12:00"))           # Guides R19, R15 mit Platzhalter
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert ok, grund
    assert p.aw.eingesetzt > 0                    # eingesetzt wird nur beim Senden


def test_alle_folgen_haben_besitzer():
    p = neu("2026-11-27T18:00")
    haus = p.welt.wohnung(N1).haus
    mail(p, "2026-11-27T18:00", MAIL1,
         {"ebene": "haus", "id": haus, "von": "2026-11-28T08:00", "bis": "2026-11-28T16:00",
          "art": "wartung"})
    mail(p, "2026-11-28T10:00", MAIL2, code_wechsel(p))
    mail(p, "2026-11-28T10:05", MAIL1,
         {"ebene": "anlage", "id": p.welt.wohnung(N1).anlage, "von": "2026-12-01T00:00",
          "art": "regel"})
    infos = [v for v in p.vorgaenge.values() if v.fallart == "information"]
    assert len(infos) == 3
    tickets = [tk for v in infos for tk in v.tickets.values()]
    assert tickets
    for tk in tickets:
        assert tk.soll.abteilung, tk.id
        assert tk.soll.frist is not None, tk.id
