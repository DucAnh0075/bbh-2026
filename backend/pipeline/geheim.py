"""Geheimnisse: Tresor, Platzhalter und Schutz (Spec §9, §21).

Codes, Passwörter und Schließfach-Codes liegen nur im `Tresor`, je Schlüssel
(`code:<schloss>:<res>`, `haus:<haus>:<gueltig_ab>`, `ersatz:<wohnung>`, `wlan:<wohnung>`).
Nachrichten tragen Platzhalter `{geheim:<schlüssel>}`; nur `Aussenwelt.senden` setzt ein.
`schutz(text)` ist der zentrale Filter für alles, was Protokoll, Sichten, API,
Aufzeichnungen und Gemini sehen: Ziffernfolgen mit 4–8 Stellen (auch mit `#`) und alle
bekannten Geheimnisse werden zu `[geheim:<4 Buchstaben a–p>]`, einem stabilen Token aus
dem Wert (R54: Buchstaben statt Hex, damit kein Token wie ein Code aussieht).
"""
import hashlib
import re
from collections.abc import Iterable
from datetime import date, datetime, time

from pipeline.einstellungen import TZ

SALZ = "bbh"
PLATZHALTER = re.compile(r"\{geheim:([^{}]+)\}")
_TOKEN = r"\[geheim(?::[a-p]{4})?\]"
_ZIFFERN = r"(?<![\w-])\d{4,8}#?(?!\w)"   # wie Task 1 (protokoll.zahlenschutz)
_MIN_LAENGE = 6
# Vollständige Datumsangaben sind keine Codes: ISO-Datum (mit optionaler Uhrzeit) und TT.MM.JJJJ
# bleiben stehen. Nur das ganze Muster zählt: „Code 2026“ oder „2026#“ werden weiter maskiert.
_JAHR, _MONAT, _TAG = r"(?:19|20)\d{2}", r"(?:0[1-9]|1[0-2])", r"(?:0[1-9]|[12]\d|3[01])"
_DATUM = (rf"(?<![\w-]){_JAHR}-{_MONAT}-{_TAG}"
          r"(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?(?![\w#-])"
          rf"|(?<![\w.])(?:{_TAG}|[1-9])\.(?:{_MONAT}|[1-9])\.{_JAHR}(?![\w#])")

# Werte, die ein Tresor kennt: `schutz` filtert sie auch ohne Ziffernmuster (WLAN-Passwörter).
# Nur Werte, die nicht wie gewöhnliche Wörter aussehen (siehe `_merkenswert`).
_bekannt: set[str] = set()


def _merkenswert(wert) -> bool:
    """Nicht rein numerisch (die deckt das Ziffernmuster), mindestens 6 Zeichen und eine
    Ziffer oder gemischte Groß-/Kleinschreibung (WLAN-artig). „Gast“ wird nie gemerkt."""
    if wert is None:
        return False
    w = _norm(wert)
    if len(w) < _MIN_LAENGE or w.isdigit():
        return False
    return any(c.isdigit() for c in w) or (any(c.isupper() for c in w) and any(c.islower() for c in w))


def _norm(wert: str) -> str:
    return str(wert).strip().rstrip("#").strip()


def token(wert: str) -> str:
    """Stabiles Token: gleicher Wert, gleiches Token (sha256 mit festem Salz)."""
    h = hashlib.sha256((SALZ + _norm(wert)).encode("utf-8")).hexdigest()[:4]
    return "[geheim:" + "".join(chr(ord("a") + int(z, 16)) for z in h) + "]"


def registrieren(werte: Iterable[str]) -> None:
    """Merkt Werte, die `schutz` immer filtert (Tresor-Inhalt, `welt.geheimnisse`)."""
    for w in werte:
        if _merkenswert(w):
            _bekannt.add(str(w).strip())


def vergessen() -> None:
    """Leert die Liste bekannter Werte (Testbeginn, Szenario-Start)."""
    _bekannt.clear()


def schutz(text: str, werte: Iterable[str] | None = None) -> str:
    """Ersetzt Codes durch Tokens. Bestehende Tokens bleiben (idempotent)."""
    if not text:
        return text
    bekannte = set(_bekannt)
    if werte is not None:
        bekannte |= {str(w).strip() for w in werte if _merkenswert(w)}
    teile = [_TOKEN]
    # Bekannte Werte nur als ganzes Wort (sonst zerschnitte ein Code eine Kennung wie rsv-…).
    teile += [rf"(?<![\w-]){re.escape(w)}(?!\w)" for w in sorted(bekannte, key=len, reverse=True)]
    teile.append(_DATUM)
    teile.append(_ZIFFERN)
    muster = re.compile("|".join(f"(?:{t})" for t in teile))

    def ersetzen(m: re.Match) -> str:
        if re.fullmatch(_TOKEN, m.group(0)) or re.fullmatch(_DATUM, m.group(0)):
            return m.group(0)
        return token(m.group(0))

    return muster.sub(ersetzen, text)


def _gueltig_ab(endung: str) -> datetime | None:
    try:
        wert = datetime.fromisoformat(endung)
    except ValueError:
        try:
            wert = datetime.combine(date.fromisoformat(endung), time(0))
        except ValueError:
            return None
    return wert.replace(tzinfo=TZ) if wert.tzinfo is None else wert.astimezone(TZ)


class Tresor:
    """Hält Geheimnisse je Schlüssel. Gibt Werte nie heraus außer über `einsetzen`."""

    def __init__(self, werte: dict[str, str] | None = None):
        self._werte: dict[str, str] = dict(werte or {})
        registrieren(self._werte.values())

    @classmethod
    def aus_welt(cls, welt) -> "Tresor":
        return cls(getattr(welt, "geheimnisse", None) or {})

    def ablegen(self, schluessel: str, wert: str) -> None:
        self._werte[schluessel] = wert
        registrieren([wert])

    def hat(self, schluessel: str) -> bool:
        return schluessel in self._werte

    def schluessel(self, praefix: str = "") -> list[str]:
        return sorted(k for k in self._werte if k.startswith(praefix))

    def umbenennen(self, alt: str, neu: str) -> None:
        """Ein Code zieht mit der Buchung um (`code_umziehen`)."""
        if alt in self._werte and alt != neu:
            self._werte[neu] = self._werte.pop(alt)

    def token_von(self, schluessel: str) -> str | None:
        """Token des Werts (Stufe 5 vergleicht Codes, ohne sie zu sehen)."""
        return token(self._werte[schluessel]) if schluessel in self._werte else None

    def einsetzen(self, text: str) -> str:
        """Ersetzt `{geheim:<schlüssel>}` durch den Wert. Nur `Aussenwelt.senden` ruft das.
        Unbekannte Schlüssel bleiben als Platzhalter stehen."""
        return PLATZHALTER.sub(lambda m: self._werte.get(m.group(1), m.group(0)), text)

    def anzahl_einsetzbar(self, text: str) -> int:
        return sum(1 for m in PLATZHALTER.finditer(text) if m.group(1) in self._werte)

    def gueltig(self, praefix: str, zeitpunkt: datetime) -> str | None:
        """Schlüssel `<praefix>:<gueltig_ab>` des am Zeitpunkt gültigen Werts (spätestes
        `gueltig_ab` ≤ Zeitpunkt). Ein Schlüssel ohne lesbares Datum gilt seit jeher."""
        beste: tuple[datetime | None, str] | None = None
        for k in self._werte:
            if not k.startswith(praefix + ":"):
                continue
            ab = _gueltig_ab(k[len(praefix) + 1:])
            if ab is not None and ab > zeitpunkt:
                continue
            if beste is None or (ab is not None and (beste[0] is None or ab > beste[0])):
                beste = (ab, k)
        return beste[1] if beste else None
