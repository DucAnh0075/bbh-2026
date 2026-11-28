"""Fester Katalog der Überbrückungs-Aktionen für den Sonderweg (Spec §5.2).

Die KI darf nur Namen aus diesem Katalog vorschlagen; alles andere wird verworfen.
Preise stehen in `beispieldaten/preise.json` (Schlüssel, mit `+` summiert).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class KatalogAktion:
    name: str
    abteilung: str
    aktion: str                 # Aktion des Abteilungs-Tickets (V3)
    ergebnis: str               # geschuldetes Ergebnis als Satz
    geld: bool = False
    preis: str | None = None    # Preisschlüssel, mehrere mit `+`; `None` = Betrag offen
    traeger: str = ""           # Kostenträger, falls nicht der Standard (z. B. `arbio`)


KATALOG: dict[str, KatalogAktion] = {a.name: a for a in (
    KatalogAktion("ersatzgeraet_bringen", "objektbetreuung", "auftrag",
                  "Ersatzgerät (z. B. Heizlüfter) zum Gast bringen"),
    KatalogAktion("techniker_zuschlag", "handwerker", "auftrag",
                  "Techniker noch heute mit Zuschlag schicken", geld=True, preis="anfahrt+zuschlag"),
    KatalogAktion("hotel_nacht", "zentrale_planung", "hotel",
                  "Hotel für die Nacht organisieren", geld=True, preis="hotel_nacht", traeger="arbio"),
    KatalogAktion("reststornierung_anbieten", "gaestekommunikation", "erstattung",
                  "Restnächte kostenlos zum Storno anbieten", geld=True),
    KatalogAktion("engmaschig_informieren", "gaestekommunikation", "auftrag",
                  "Gast alle 30 Minuten über den Stand informieren"),
    KatalogAktion("eigentuemer_fragen", "objektbetreuung", "frage",
                  "Eigentümer über die Objektbetreuung um Zustimmung bitten"),
    # Fassung 4, Teil B: Wäsche-Service, Geld unter der Freigabe-Schwelle
    KatalogAktion("waesche_service", "reinigung", "auftrag",
                  "Wäsche-Service für den Gast organisieren", geld=True, preis="waesche_service"),
)}
