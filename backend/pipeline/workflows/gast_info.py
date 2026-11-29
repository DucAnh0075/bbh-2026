"""Gast-Information: Vorlagen und Nachrichten-Tickets (Spec §3.9 Regel 2, §17.5; R31, R36).

Texte ohne Beträge. Andere Sprachen als Deutsch bekommen Englisch.
"""
import hashlib
import json
from datetime import datetime

from pipeline.modell import Reservierung, SollTicket

VORLAGEN: dict[str, dict[str, str]] = {
    "angebot": {
        "de": "Es tut uns leid, dass in {wohnung} etwas nicht funktioniert. Wir können Ihnen "
              "{ausweich} anbieten, gleichwertig und sofort frei. Möchten Sie umziehen? "
              "Bitte antworten Sie mit Ja oder Nein.",
        "en": "We are sorry that something is not working in {wohnung}. We can offer you "
              "{ausweich}, equivalent and available right away. Would you like to move? "
              "Please reply yes or no.",
    },
    "umzug_geplant": {
        "de": "Danke! Wir bereiten {ausweich} für Sie vor und melden uns, sobald Sie "
              "umziehen können.",
        "en": "Thank you! We are preparing {ausweich} for you and will let you know as soon "
              "as you can move.",
    },
    "umzug_abgesagt": {
        "de": "Der Umzug ist leider nicht mehr möglich. Wir lassen den Schaden in {wohnung} "
              "so schnell wie möglich reparieren.",
        "en": "Unfortunately the move is no longer possible. We are having {wohnung} "
              "repaired as quickly as possible.",
    },
    "ersatz_kommt": {
        "de": "Wir bringen Ihnen einen Ersatz ({teil}) aus unserem Lager nach {wohnung}, bis {termin}.",
        "en": "We are bringing you a replacement ({teil}) from our stock to {wohnung} by {termin}.",
    },
    "handwerker_kommt": {
        "de": "Wir haben einen Handwerker für {wohnung} beauftragt. Er kommt bis {termin}.",
        "en": "We have booked a technician for {wohnung}. They will come by {termin}.",
    },
    "wir_klaeren": {
        "de": "Wir kümmern uns um das Problem in {wohnung} und klären gerade die nächsten "
              "Schritte. Wir melden uns bald.",
        "en": "We are taking care of the issue in {wohnung} and are arranging the next "
              "steps. We will get back to you soon.",
    },
    "behoben": {
        "de": "Das Problem in {wohnung} ist behoben. Bitte sagen Sie uns, falls noch etwas "
              "nicht stimmt.",
        "en": "The issue in {wohnung} has been fixed. Please let us know if anything is "
              "still not right.",
    },
    "haus_stoerung": {
        "de": "Es gibt eine Störung im ganzen Haus. Die Hausverwaltung arbeitet daran, "
              "erwartet: {dauer}. Wir halten Sie auf dem Laufenden.",
        "en": "There is a disruption affecting the whole building. Building management is "
              "working on it, expected: {dauer}. We will keep you updated.",
    },
    "extern_stoerung": {
        "de": "Die Störung liegt bei einem externen Anbieter. Erwartete Behebung: {dauer}. "
              "Wir halten Sie auf dem Laufenden.",
        "en": "The disruption lies with an external provider. Expected fix: {dauer}. "
              "We will keep you updated.",
    },
    "ueberbrueckung": {
        "de": "Die Reparatur in {wohnung} folgt bald. Bis dahin unser Tipp: {tipp}.",
        "en": "The repair in {wohnung} will follow soon. Until then, our tip: {tipp}.",
    },
    "storno_angebot": {
        "de": "Leider können wir das Problem in {wohnung} nicht rechtzeitig beheben, und es "
              "ist keine andere Wohnung frei. Sie können die restlichen Nächte kostenlos "
              "stornieren. Möchten Sie das?",
        "en": "Unfortunately we cannot fix the issue in {wohnung} in time, and no other "
              "apartment is available. You can cancel the remaining nights free of charge. "
              "Would you like that?",
    },
    "storno_bestaetigt": {
        "de": "Wir haben Ihre restlichen Nächte storniert. Die Erstattung ist veranlasst.",
        "en": "We have cancelled your remaining nights. The refund has been initiated.",
    },
    "rueckfrage": {
        "de": "Kurze Frage zu {wohnung}: Ist das Problem noch da?",
        "en": "A quick question about {wohnung}: is the issue still there?",
    },
    "proaktiv_heizung": {
        "de": "Kurze Nachfrage zu {wohnung}: Im Haus gibt es eine Heizungsstörung. Funktioniert Ihre Heizung aktuell?",
        "en": "Quick check regarding {wohnung}: there is a heating issue in the building. Is your heating working?",
    },
}


class _Leer(dict):
    def __missing__(self, schluessel: str) -> str:
        return ""


def vorlage(code: str, sprache: str, /, **werte) -> str:
    """Vorlage `code` in `sprache` (sonst Englisch); fehlende Platzhalter werden leer (R31)."""
    eintrag = VORLAGEN[code]
    roh = eintrag["de"] if sprache == "de" else eintrag["en"]
    return roh.format_map(_Leer({n: "" if w is None else w for n, w in werte.items()}))


def text(code: str, sprache: str, /, **werte) -> str:
    """Gasttext. Mit `ki=` (Stufe 4, Spec §32) formuliert die KI in der Sprache des Gastes;
    ohne KI, bei Fehler oder ungültigem Text gilt die Vorlage."""
    ki = werte.pop("ki", None)
    if ki is None:
        return vorlage(code, sprache, **werte)
    from pipeline.formulieren import formulieren

    return formulieren(code, sprache, werte, ki)


def _version(stand: dict) -> str:
    return hashlib.sha256(json.dumps(stand, sort_keys=True).encode("utf-8")).hexdigest()[:6]


def ticket(v, res: Reservierung, code: str, frist: datetime | None,
           stand: dict | None = None, *, welt=None, **werte) -> SollTicket:
    """Nachricht an den Gast. Mit `stand` bekommt der Schlüssel eine Version (R36);
    mit `welt` werden die Namen von Wohnung und Ausweich eingesetzt (R31);
    `ki=` in `werte` lässt Stufe 4 formulieren (T40), Schlüssel und Version bleiben gleich."""
    if welt is not None:
        werte.setdefault("wohnung", welt.wohnung(res.wohnung_id).name)
        ausweich = v.dringlichkeit.ausweich_id if v.dringlichkeit else None
        if ausweich:
            werte.setdefault("ausweich", welt.wohnung(ausweich).name)
    schluessel = f"gaestekommunikation/info/{res.id}/{code}#{v.runde}"
    details: tuple[tuple[str, str], ...] = (("res", res.id), ("text", text(code, res.sprache, **werte)))
    if stand:
        schluessel += f".{_version(stand)}"
        details += (("stand", json.dumps(stand, sort_keys=True)),)
    return SollTicket(schluessel=schluessel, abteilung="gaestekommunikation", aktion="nachricht",
                      ergebnis=f"Gast informieren: {code}", frist=frist, endgueltig=True,
                      details=details)
