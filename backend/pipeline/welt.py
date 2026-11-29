"""Liest eine Datenwelt (Paket oder Miniwelt) in der Form des Datenpakets (Spec §3.3, §11).

Im Code stehen nur Feldnamen des Schemas und Team-Kennungen, keine Inhalte.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import date, datetime, time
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

# Gültigkeitsbeginn für Codes ohne Datum (`defaultCode`): gilt seit jeher (Spec §21).
IMMER = "1970-01-01T00:00:00+01:00"

# Absender (`sentBy`) → Rolle einer Nachricht
ROLLE_ABSENDER = {"Auto-reply": "auto_reply", "Arbio (automatic message)": "automatik"}

# Ebenen in Vererbungsreihenfolge (Spec §17.3: Stadt → Anlage → Haus → Wohnung)
EBENEN = ("city", "property", "building")

WOCHENTAGE = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_TAG = r"(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(?:day|days|s)?\b"
_UHR = re.compile(r"(\d{1,2}):(\d{2})\s*(?:to|-|–)\s*(\d{1,2}):(\d{2})")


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


def _lesen_dict(ordner: Path, name: str) -> dict:
    datei = ordner / name
    if not datei.exists():
        return {}
    daten = json.loads(datei.read_text(encoding="utf-8"))
    return daten if isinstance(daten, dict) else {}


def _tage(text: str) -> set[int] | None:
    """Wochentage eines Abschnitts der Erreichbarkeit; `None`, wenn keine genannt sind."""
    if "every day" in text or "daily" in text:
        tage = set(range(7))
    elif "weekday" in text:
        tage = set(range(5))
    elif "weekend" in text:
        tage = {5, 6}
    else:
        tage = set()
        spanne = re.search(_TAG + r"\s*(?:to|-|–)\s*" + _TAG, text)
        if spanne:
            von, bis = WOCHENTAGE[spanne.group(1)[:3]], WOCHENTAGE[spanne.group(2)[:3]]
            tage = {(von + i) % 7 for i in range((bis - von) % 7 + 1)}
        else:
            tage = {WOCHENTAGE[m.group(1)[:3]] for m in re.finditer(r"\b" + _TAG, text)}
        if not tage:
            return None
    ausser = re.search(r"except\s+" + _TAG, text)
    if ausser:
        tage.discard(WOCHENTAGE[ausser.group(1)[:3]])
    return tage


def zeitfenster(verfuegbarkeit: str | None) -> list[tuple[frozenset[int], time | None, time | None, str]]:
    """Zerlegt eine Erreichbarkeit („Mon to Fri 07:30 to 16:30, Sat 08:00 to 12:00“) in Fenster
    `(wochentage, von, bis, abschnitt)`. Ohne Uhrzeit gilt der ganze Tag; `bis <= von` reicht in
    den nächsten Tag (der Wochentag ist der des Beginns)."""
    if not verfuegbarkeit:
        return []
    text = re.sub(r"\b\d{1,2}\.\d{1,2}\.(\d{2,4})?", "", verfuegbarkeit.lower())
    teile = []
    for abschnitt in re.split(r"[.,;]", text):
        abschnitt = abschnitt.strip()
        if not abschnitt or "not reachable" in abschnitt:
            continue
        uhr = _UHR.search(abschnitt)
        zeiten = (time(int(uhr[1]) % 24, int(uhr[2])), time(int(uhr[3]) % 24, int(uhr[4]))) if uhr else None
        teile.append([_tage(abschnitt), zeiten, abschnitt])
    fenster = []
    i = 0
    while i < len(teile):
        tage, zeiten, abschnitt = teile[i]
        # „23:00 to 07:00, Fri to Sun“: Uhrzeit und Tage in zwei Abschnitten
        if tage is None and zeiten and i + 1 < len(teile) and teile[i + 1][0] and not teile[i + 1][1]:
            tage, abschnitt = teile[i + 1][0], abschnitt + ", " + teile[i + 1][2]
            i += 1
        i += 1
        if tage is None and zeiten is None:
            continue
        von, bis = zeiten if zeiten else (None, None)
        fenster.append((frozenset(range(7) if tage is None else tage), von, bis, abschnitt))
    return fenster


def _im_fenster(fenster, zeit: datetime) -> bool:
    tage, von, bis, _ = fenster
    tag, uhr = zeit.weekday(), zeit.time().replace(tzinfo=None)
    if von is None:
        return tag in tage
    if von < bis:
        return tag in tage and von <= uhr < bis
    return (tag in tage and uhr >= von) or ((tag - 1) % 7 in tage and uhr < bis)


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

        meta = _lesen_dict(ordner, "_meta.json")
        self.schnappschuss: datetime | None = _zeit(meta.get("snapshotAt"))
        # Codes, Passwörter (Spec §21): nur hier, aus allen anderen Feldern entfernt.
        self.geheimnisse: dict[str, str] = {}

        self._ebenen: dict[str, dict] = {p["pmsId"]: p for p in _lesen(ordner, "properties.json")}
        for ebene in self._ebenen.values():
            self._codes_entfernen(ebene, ebene.get("pmsId") or "")
        self._ebene_id: dict[str, str] = {
            pms: e.get("resourceId", "") for pms, e in self._ebenen.items()
        }
        self.personen: list[dict] = _lesen(ordner, "people.json")
        self.mails: list[dict] = _lesen(ordner, "emails.json")
        self.situationen: dict[str, dict] = {s["id"]: s for s in _lesen(ordner, "situations.json")}

        self.wohnungen: dict[str, Wohnung] = {}
        self._wohnung_roh: dict[str, dict] = {}
        for roh in _lesen(ordner, "units.json"):
            self._codes_entfernen(roh, roh["resourceId"])
            w = self._wohnung(roh)
            self.wohnungen[w.id] = w
            self._wohnung_roh[w.id] = roh
        self.reservierungen: list[Reservierung] = [
            self._reservierung(roh) for roh in _lesen(ordner, "reservations.json")
        ]
        self._res_index = {r.id: r for r in self.reservierungen}

        self.wissen: list[dict] = [self._wissen(roh) for roh in _lesen(ordner, "knowledge.json")]
        self.auftraege: list[dict] = [self._auftrag(roh) for roh in _lesen(ordner, "cleaning_and_repairs.json")]
        self.schloesser: dict[str, dict] = self._schloesser(_lesen_dict(ordner, "smart_locks.json"))
        self.gespraeche: dict[str, list[dict]] = self._gespraeche(_lesen(ordner, "conversations.json"))
        ids = ",".join(sorted(self.wohnungen))
        self.kennung: str = hashlib.sha256(ids.encode("utf-8")).hexdigest()[:12]

    # ---------- Einlesen ----------

    def _codes_entfernen(self, roh: dict, ebene: str) -> None:
        """Legt `defaultCode` und `wifiDetails.password` in `geheimnisse` und entfernt sie aus `roh`.
        Am Schloss steht danach nur der Schlüssel (`lock.geheimnis`)."""
        for schritt in (roh.get("accessInfo") or {}).get("checkInSteps") or []:
            schloss = schritt.get("lock") or {}
            code = schloss.pop("defaultCode", None)
            if code:
                schluessel = f"haus:{ebene}:{IMMER}"
                if schluessel in self.geheimnisse:   # zweiter Code derselben Ebene
                    schluessel = f"haus:{ebene}~{schritt.get('accessPoint') or schritt.get('order')}:{IMMER}"
                self.geheimnisse[schluessel] = str(code)
                schloss["geheimnis"] = schluessel
        for ort in (roh, roh.get("profile") or {}):
            wlan = ort.get("wifiDetails")
            if isinstance(wlan, dict):
                passwort = wlan.pop("password", None)
                if passwort:
                    self.geheimnisse[f"wlan:{ebene}"] = str(passwort)
                    wlan["geheimnis"] = f"wlan:{ebene}"

    def _wissen(self, roh: dict) -> dict:
        rev = roh.get("latestRevision") or {}
        return {
            "id": roh.get("resourceId", ""),
            "titel": rev.get("title") or "",
            "text": rev.get("bodyMarkdown") or rev.get("summary") or "",
            "links": [l.get("resourceId", "") for l in roh.get("links") or []
                      if l.get("linkMode", "include") == "include"],
            "revision": _zeit(rev.get("createdAt")),
            "revision_nr": rev.get("revision"),
            "ki_erlaubt": bool(roh.get("aiEligible")) and roh.get("status", "published") == "published",
            "tags": list(rev.get("tags") or []),
        }

    def _auftrag(self, roh: dict) -> dict:
        tag, uhr = roh.get("scheduledDate"), roh.get("scheduledTime")
        geplant = _zeit(f"{tag}T{uhr or '00:00'}") if tag else None
        return {
            "id": str(roh.get("jobId", "")),
            "wohnung": roh.get("unitResourceId") or "",
            "res": roh.get("reservationResourceId"),
            "art": roh.get("department") or "",
            "name": roh.get("name") or "",
            "status": roh.get("status") or "",
            "geplant": geplant,
            "fertig": _zeit(roh.get("finishedAt")),
            "wer": ", ".join(roh.get("assignees") or []),
            "notiz": roh.get("notes") or "",
        }

    def _schloesser(self, roh: dict) -> dict[str, dict]:
        schloesser = {}
        for geraet in roh.get("devices") or []:
            eintrag = copy.deepcopy(geraet)
            eintrag["codes"] = []
            schloesser[geraet["resourceId"]] = eintrag
        for c in roh.get("accessCodes") or []:
            schloss, res = c.get("smartLockResourceId", ""), c.get("reservationResourceId") or ""
            schluessel = f"code:{schloss}:{res}"
            if c.get("code"):
                self.geheimnisse[schluessel] = str(c["code"])
            eintrag = {
                "id": c.get("resourceId", ""),
                "res": res,
                "von": _zeit(c.get("validFrom")),
                "bis": _zeit(c.get("validUntil")),
                "status": c.get("status") or "",
                "geheimnis": schluessel,
            }
            schloesser.setdefault(schloss, {"resourceId": schloss, "codes": []})["codes"].append(eintrag)
        return schloesser

    def _gespraeche(self, roh: list) -> dict[str, list[dict]]:
        gespraeche: dict[str, list[dict]] = {}
        for g in roh:
            res = g.get("reservationResourceId")
            if not res:
                continue
            for n in g.get("messages") or []:
                von = n.get("sentBy")
                if n.get("isIncoming"):
                    rolle, absender = "gast", von or g.get("recipientName") or ""
                else:
                    rolle, absender = ROLLE_ABSENDER.get(von or "", "team"), von or ""
                gespraeche.setdefault(res, []).append({
                    "zeit": _zeit(n.get("date")),
                    "rolle": rolle,
                    "absender": absender,
                    "text": n.get("body") or "",
                })
        for liste in gespraeche.values():
            liste.sort(key=lambda n: n["zeit"] or datetime.min.replace(tzinfo=TZ))
        return gespraeche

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

    def land(self, wohnung_id: str) -> str:
        return self.wohnung(wohnung_id).land

    def plz(self, wohnung_id: str) -> str:
        return self.wohnung(wohnung_id).plz

    def _kette(self, wohnung_id: str) -> list[dict]:
        """Ebenen über der Wohnung, von der Stadt abwärts, ohne die Wohnung."""
        kette = []
        ebene = self._ebenen.get(self.wohnung(wohnung_id).haus)
        while ebene:
            kette.append(ebene)
            ebene = self._ebenen.get(ebene.get("parent") or "")
        return list(reversed(kette))

    # ---------- Wissen, Aufträge, Zugang (Spec §17.3) ----------

    def wissen_fuer(self, wohnung_id: str) -> list[dict]:
        """Wissenseinträge der Wohnung, dann des Hauses, der Anlage, der Stadt."""
        ziele = [wohnung_id] + [e.get("resourceId", "") for e in reversed(self._kette(wohnung_id))]
        ergebnis = []
        for ziel in ziele:
            for eintrag in self.wissen:
                if ziel in eintrag["links"] and eintrag not in ergebnis:
                    ergebnis.append(eintrag)
        return ergebnis

    def auftraege_fuer(self, wohnung_id: str) -> list[dict]:
        """Reinigungs- und Wartungsaufträge der Wohnung nach geplanter Zeit (ohne Datum zuletzt)."""
        auftraege = [a for a in self.auftraege if a["wohnung"] == wohnung_id]
        return sorted(auftraege, key=lambda a: (a["geplant"] is None, a["geplant"] or datetime.min.replace(tzinfo=TZ)))

    def check_in_schritte(self, wohnung_id: str) -> list[dict]:
        """Check-in-Schritte geerbt Stadt → Anlage → Haus → Wohnung, je nach `order`. Ohne Codes."""
        schritte = []
        for roh in self._kette(wohnung_id) + [self._wohnung_roh.get(wohnung_id, {})]:
            eigene = (roh.get("accessInfo") or {}).get("checkInSteps") or []
            schritte += sorted((copy.deepcopy(s) for s in eigene), key=lambda s: s.get("order") or 0)
        return schritte

    def schloesser_fuer(self, wohnung_id: str) -> list[dict]:
        """Smart Locks aus den geerbten Check-in-Schritten."""
        ergebnis = []
        for schritt in self.check_in_schritte(wohnung_id):
            schloss = (schritt.get("lock") or {}).get("smartLockResourceId")
            if schloss in self.schloesser and self.schloesser[schloss] not in ergebnis:
                ergebnis.append(self.schloesser[schloss])
        return ergebnis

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

    def erreichbar(self, person: dict, zeit: datetime, stichwort: str | None = None,
                   ohne: str | None = None) -> bool:
        """Liegt `zeit` in einem Fenster der Erreichbarkeit (`attributes.availability`)?
        Mit `stichwort` zählen nur Fenster, deren Abschnitt es enthält (z. B. „on call“),
        mit `ohne` nur Fenster, deren Abschnitt es nicht enthält (K5)."""
        zeit = zeit.astimezone(TZ)
        verfuegbarkeit = (person.get("attributes") or {}).get("availability")
        return any(
            _im_fenster(f, zeit)
            for f in zeitfenster(verfuegbarkeit)
            if (stichwort is None or stichwort in f[3]) and (ohne is None or ohne not in f[3])
        )

    def dienstleister(self, stadt: str, gewerk: str, zeit: datetime | None = None) -> dict | None:
        """Techniker der Stadt mit passendem Gewerk (Spec §17.12, R42).

        Mit `zeit` geht ein jetzt erreichbarer Betrieb vor; ist keiner erreichbar, kommt der erste
        passende (der Betrieb existiert, er arbeitet nur später).
        """
        if gewerk == "reinigung":
            return self.reinigung(stadt)
        if gewerk == "objektbetreuung":
            return self.team("objektbetreuung", stadt)
        passend = [
            p for p in self.personen
            if p.get("type") == "Technician" and self._stadt_von(p) == stadt and gewerk in self.gewerke(p)
        ]
        if zeit is not None:
            jetzt = [p for p in passend if self.erreichbar(p, zeit)]
            if jetzt:
                return jetzt[0]
        return passend[0] if passend else None

    def rufbereitschaft(self, stadt: str, zeit: datetime) -> dict | None:
        """Wer hat in der Stadt zu `zeit` Rufbereitschaft („on call“)? Mitarbeitende vor Teams."""
        kandidaten = [
            p for p in self.personen
            if p.get("type") in ("Employee", "Team") and self._stadt_von(p) == stadt
            and self.erreichbar(p, zeit, "on call")
        ]
        kandidaten.sort(key=lambda p: p.get("type") != "Employee")
        for p in kandidaten:
            # „On call this weekend: <Vorname>“ verweist auf die Person, die wirklich Dienst hat.
            verweis = re.search(r"on call[^:]*:\s*(\w+)", ((p.get("attributes") or {}).get("availability") or "").lower())
            if verweis:
                for q in kandidaten:
                    if q is not p and (q.get("name") or "").lower().startswith(verweis.group(1)):
                        return q
        return kandidaten[0] if kandidaten else None

    def nachtdienst(self, zeit: datetime) -> dict | None:
        """Wer hat zu `zeit` Nachtdienst (Beschreibung oder Erreichbarkeit nennt „night“)?"""
        for p in self.personen:
            text = ((p.get("description") or "") + " " + ((p.get("attributes") or {}).get("availability") or "")).lower()
            if "night" in text and self.erreichbar(p, zeit):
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
