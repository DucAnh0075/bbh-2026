"""Liest eine Datenwelt (Paket oder Miniwelt) in der Form des Datenpakets (Spec §3.3, §11).

Im Code stehen nur Feldnamen des Schemas und Team-Kennungen, keine Inhalte.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pipeline import regeln
from pipeline.einstellungen import TZ
from pipeline.modell import Reservierung, Wohnung

INAKTIV = {"cancelled", "expired", "no_show"}

# Abteilung → Team-Kennung im Personenverzeichnis (objektbetreuung: nach Stadt)
TEAMS = {
    "gaestekommunikation": "guest_comm_de_at",
    "gaesteservice": "guest_experience",
    "zentrale_planung": "central_ops",
    "finanzen": "finops",
}

# Symptom → Feld in profile.technical
TECHNIK_FELD = {"keine_heizung": "heizung", "therme_stoerung": "heizung", "kein_warmwasser": "warmwasser"}
HAUSTECHNIK = ("central", "building", "district")
EIGENE_TECHNIK = ("own", "gas boiler", "gastherme", "electric", "ac ", "night storage")


def _lesen(ordner: Path, name: str) -> list:
    datei = ordner / name
    if not datei.exists():
        return []
    return json.loads(datei.read_text(encoding="utf-8"))


def _zeit(text: str | None) -> datetime | None:
    """ISO-Zeit, normalisiert auf Europe/Berlin (R28)."""
    if not text:
        return None
    zeit = datetime.fromisoformat(text)
    return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)


def _text(wert) -> str | None:
    return wert.strip() if isinstance(wert, str) and wert.strip() else None


class Welt:
    def __init__(self, ordner: Path):
        ordner = Path(ordner)
        # Das Paket liegt je nach Ablage direkt im Ordner oder in `data/`.
        if not (ordner / "units.json").exists():
            if (ordner / "data" / "units.json").exists():
                ordner = ordner / "data"
            elif ordner.name == "data" and (ordner.parent / "units.json").exists():
                ordner = ordner.parent
        self.ordner = ordner
        self.ist_paket: bool = not (ordner / "MINIWELT.md").exists()

        self._ebenen: dict[str, dict] = {p["pmsId"]: p for p in _lesen(ordner, "properties.json")}
        self.personen: list[dict] = _lesen(ordner, "people.json")
        self.mails: list[dict] = _lesen(ordner, "emails.json")
        self.situationen: dict[str, dict] = {s["id"]: s for s in _lesen(ordner, "situations.json")}

        self.wohnungen: dict[str, Wohnung] = {}
        for roh in _lesen(ordner, "units.json"):
            w = self._wohnung(roh)
            self.wohnungen[w.id] = w
        self.reservierungen: list[Reservierung] = [
            self._reservierung(roh) for roh in _lesen(ordner, "reservations.json")
        ]
        self._res_index = {r.id: r for r in self.reservierungen}
        ids = ",".join(sorted(self.wohnungen))
        self.kennung: str = hashlib.sha256(ids.encode("utf-8")).hexdigest()[:12]

    # ---------- Einlesen ----------

    def _stadt_ebene(self, pms: str) -> dict:
        ebene = self._ebenen.get(pms, {})
        while ebene and ebene.get("layer") != "city" and ebene.get("parent"):
            ebene = self._ebenen.get(ebene["parent"], {})
        return ebene if ebene.get("layer") == "city" else {}

    def _wohnung(self, roh: dict) -> Wohnung:
        profil = roh.get("profile") or {}
        technik = profil.get("technical") or {}
        haus = roh.get("parent") or ""
        anlage = (self._ebenen.get(haus) or {}).get("parent") or ""
        anlage_roh = self._ebenen.get(anlage) or {}
        stadt = self._stadt_ebene(haus)
        geraete = roh.get("equipmentAndAmenities") or []
        hausregeln = anlage_roh.get("houseRules") or {}
        adresse = (anlage_roh.get("profile") or {}).get("address") or {}
        stockwerk = profil.get("floor")
        return Wohnung(
            id=roh["resourceId"],
            name=profil.get("name", ""),
            haus=haus,
            anlage=anlage,
            stadt=stadt.get("city", ""),
            plaetze=int(roh.get("maxOccupancy") or 0),
            betten=len(profil.get("beds") or []),
            haustiere_max=int(roh.get("maxPetsAllowed") or 0),
            babys_max=int(roh.get("maxInfantsAllowed") or 0),
            stockwerk=int(stockwerk) if isinstance(stockwerk, int) else None,
            heizung=_text(technik.get("heating")),
            warmwasser=_text(technik.get("boiler")),
            ausstattung=tuple(g.get("name", "") for g in geraete),
            land=stadt.get("country") or "",
            plz=adresse.get("zipCode") or "",
            ausstattung_status=tuple(
                (
                    g.get("name", ""),
                    g.get("status") or "",
                    g.get("statusNote") or g.get("notes") or "",
                    g.get("location") or "",
                    bool(g.get("isOnDemand")),
                )
                for g in geraete
            ),
            parken=(profil.get("facilities") or {}).get("parking"),
            checkout_zeit=hausregeln.get("checkOutTime") or "11:00",
        )

    def _reservierung(self, roh: dict) -> Reservierung:
        gast = roh.get("guest") or {}
        gruppe = gast.get("composition") or {}
        preise = roh.get("pricing") or {}
        daten = roh.get("operationalData") or {}
        reise = gast.get("trip") or {}
        preis = preise.get("nightlyRate")
        wohnung = self.wohnungen.get(roh.get("unitResourceId", ""))
        return Reservierung(
            id=roh["resourceId"],
            wohnung_id=roh.get("unitResourceId", ""),
            anreise=date.fromisoformat(roh["arrivalDate"][:10]),
            abreise=date.fromisoformat(roh["departureDate"][:10]),
            gast_name=gast.get("fullName") or "",
            sprache=gast.get("preferredLanguage") or "de",
            erwachsene=int(gruppe.get("adults") or 0),
            kinder=int(gruppe.get("children") or 0),
            babys=int(gruppe.get("infants") or 0),
            haustiere=int(gruppe.get("pets") or 0),
            notizen=daten.get("guestNotes") or "",
            aktiv=roh.get("lifecycleState") not in INAKTIV,
            nachtpreis=float(preis) if preis is not None else None,
            anreise_zeit=roh.get("checkInTime") or "15:00",
            abreise_zeit=roh.get("checkOutTime") or (wohnung.checkout_zeit if wohnung else "11:00"),
            kanal=roh.get("channelName") or "",
            erstellt=_zeit(roh.get("reservationCreatedAt")),
            zahlstatus=roh.get("paymentState") or "paid",
            gesamt=float(roh.get("totalPrice") or 0.0),
            bezahlt=float(roh.get("totalPaid") or 0.0),
            extras=tuple(
                (e.get("name", ""), float(e.get("amount") or 0.0), e.get("status") or "")
                for e in preise.get("extras") or []
            ),
            rechnung_an=daten.get("invoiceTo"),
            zweck=reise.get("purposeOfTravel") or "",
            eta=reise.get("estimatedArrivalTime"),
            kaution=float(preise.get("securityDepositFee") or 0.0),
            storno_regel=roh.get("cancellationPolicy") or "",
        )

    # ---------- Abfragen ----------

    def wohnung(self, id: str) -> Wohnung:
        return self.wohnungen[id]

    def reservierung(self, id: str) -> Reservierung:
        return self._res_index[id]

    def im_haus(self, haus: str) -> list[str]:
        return sorted(w.id for w in self.wohnungen.values() if w.haus == haus)

    def in_anlage(self, anlage: str) -> list[str]:
        return sorted(w.id for w in self.wohnungen.values() if w.anlage == anlage)

    def in_stadt(self, stadt: str) -> list[str]:
        return sorted(w.id for w in self.wohnungen.values() if w.stadt == stadt)

    def aufloesen(self, kennung: str, art: Literal["wohnung", "reservierung"]) -> str:
        """Situationsnummer → erste ID aus `refs`; alles andere unverändert."""
        situation = self.situationen.get(kennung)
        if situation is None:
            return kennung
        feld = "unitResourceIds" if art == "wohnung" else "reservationResourceIds"
        ids = (situation.get("refs") or {}).get(feld) or []
        return ids[0] if ids else kennung

    def ereignis(self, situation: str, index: int) -> dict:
        return self.situationen[situation]["whatCanStillHappen"][index]

    # ---------- Personen ----------

    def _stadt_von(self, person: dict) -> str | None:
        return (person.get("attributes") or {}).get("city")

    def team(self, abteilung: str, stadt: str) -> dict | None:
        if abteilung == "objektbetreuung":
            for p in self.personen:
                if p.get("name", "").startswith("property_management") and self._stadt_von(p) == stadt:
                    return p
            return None
        name = TEAMS.get(abteilung)
        if name is None:
            return None
        return next((p for p in self.personen if p.get("name") == name), None)

    def gewerke(self, person: dict) -> set[str]:
        """Gewerke eines Verzeichniseintrags aus seiner Beschreibung (regeln.VERZEICHNIS_GEWERK)."""
        beschreibung = (person.get("description") or "").lower()
        return {
            gewerk
            for stichwort, liste in regeln.VERZEICHNIS_GEWERK.items()
            if stichwort in beschreibung
            for gewerk in liste
        }

    def dienstleister(self, stadt: str, gewerk: str, zeit: datetime | None = None) -> dict | None:
        """Erster Techniker der Stadt mit passendem Gewerk (Spec §17.12, R42).

        `zeit` ist für die Erreichbarkeit vorgesehen und wird noch nicht ausgewertet.
        """
        if gewerk == "reinigung":
            return self.reinigung(stadt)
        if gewerk == "objektbetreuung":
            return self.team("objektbetreuung", stadt)
        for p in self.personen:
            if p.get("type") == "Technician" and self._stadt_von(p) == stadt and gewerk in self.gewerke(p):
                return p
        return None

    def handwerker(self, stadt: str) -> dict | None:
        """Kurzform für `dienstleister(stadt, "sanitaer")` (R42)."""
        return self.dienstleister(stadt, "sanitaer")

    def reinigung(self, stadt: str) -> dict | None:
        for p in self.personen:
            if (
                p.get("type") == "Team"
                and (p.get("description") or "").startswith("Cleaning partner")
                and self._stadt_von(p) == stadt
            ):
                return p
        return None

    # ---------- Preise und Technik ----------

    def nachtpreis(self, wohnung_id: str) -> float | None:
        kandidaten = [
            r for r in self.reservierungen
            if r.wohnung_id == wohnung_id and r.aktiv and r.nachtpreis is not None
        ]
        if not kandidaten:
            return None
        return max(kandidaten, key=lambda r: r.anreise).nachtpreis

    def reinigungspreis(self, wohnung_id: str) -> float:
        anlage = self._ebenen.get(self.wohnung(wohnung_id).anlage) or {}
        for gebuehr in (anlage.get("profile") or {}).get("fees") or []:
            if gebuehr.get("name") == "Cleaning fee":
                return float(gebuehr.get("amount") or 0.0)
        return 0.0

    def eigene_technik(self, wohnung_id: str, symptom: str) -> bool | None:
        """True: eigene Technik. False: hängt an der Haustechnik. None: unbekannt (Spec §3.3)."""
        feld = TECHNIK_FELD.get(symptom)
        if feld is None:
            return None
        text = getattr(self.wohnung(wohnung_id), feld)
        if not text:
            return None
        text = text.lower()
        if any(w in text for w in HAUSTECHNIK):
            return False
        if any(w in text for w in EIGENE_TECHNIK):
            return True
        return None
