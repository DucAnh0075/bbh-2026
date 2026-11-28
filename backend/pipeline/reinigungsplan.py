"""Reinigungsplan: Reinigungs- und Wartungsaufträge je Wohnung (Spec §17.2, V10).

Arbeitet auf Kopien der Aufträge (Form aus Task 22: `id, wohnung, res, art, name, status,
geplant, fertig, wer, notiz`; Rohfelder des Pakets werden auch verstanden).
Gestrichene Aufträge bleiben erhalten und können wiederhergestellt werden.
"""
import re
import statistics
from datetime import date, datetime, timedelta

from pipeline.einstellungen import TZ

GESTRICHEN = "gestrichen"
FERTIG = "finished"
# Reinigungen, die keine Abreise-Reinigung sind (Name des Auftrags im Reinigungssystem).
_KEINE_ABREISE = re.compile(r"zwischen|extra|interim|back", re.IGNORECASE)


def _zeit(wert) -> datetime | None:
    if wert is None or wert == "":
        return None
    if isinstance(wert, datetime):
        z = wert
    else:
        z = datetime.fromisoformat(str(wert))
    return z.replace(tzinfo=TZ) if z.tzinfo is None else z.astimezone(TZ)


def _normalisieren(roh: dict) -> dict:
    geplant = roh.get("geplant")
    if geplant is None and roh.get("scheduledDate"):
        geplant = f"{roh['scheduledDate']}T{roh.get('scheduledTime') or '00:00'}"
    wer = roh.get("wer")
    if wer is None:
        wer = ", ".join(roh.get("assignees") or [])
    job = {
        "id": str(roh.get("id", roh.get("jobId", ""))),
        "wohnung": roh.get("wohnung", roh.get("unitResourceId")),
        "res": roh.get("res", roh.get("reservationResourceId")),
        "art": roh.get("art", roh.get("department", "housekeeping")),
        "name": roh.get("name", ""),
        "status": roh.get("status", "not_started"),
        "geplant": _zeit(geplant),
        "fertig": _zeit(roh.get("fertig", roh.get("finishedAt"))),
        "wer": wer or "",
        "notiz": roh.get("notiz", roh.get("notes", "")) or "",
    }
    if "abreise" in roh:
        job["abreise"] = bool(roh["abreise"])
    return job


class Reinigungsplan:
    def __init__(self, auftraege: list[dict]):
        self._jobs: dict[str, dict] = {}
        for roh in auftraege:
            job = _normalisieren(roh)
            self._jobs[job["id"]] = job
        self._vorher: dict[str, str] = {}   # Status vor dem Streichen
        self._neu = 0

    @classmethod
    def aus_welt(cls, welt) -> "Reinigungsplan":
        return cls(getattr(welt, "auftraege", None) or [])

    # --- Lesen ----------------------------------------------------------

    def job(self, job_id: str) -> dict:
        return self._jobs[job_id]

    def alle(self) -> list[dict]:
        return list(self._jobs.values())

    def _aktiv(self):
        return (j for j in self._jobs.values() if j["status"] != GESTRICHEN)

    @staticmethod
    def ist_abreise(job: dict) -> bool:
        if "abreise" in job:
            return job["abreise"]
        return job["art"] == "housekeeping" and not _KEINE_ABREISE.search(job["name"] or "")

    def job_fuer_abreise(self, res_id: str) -> str | None:
        """Die (späteste) Abreise-Reinigung einer Buchung, die nicht gestrichen ist."""
        treffer = [j for j in self._aktiv() if j["res"] == res_id and self.ist_abreise(j)]
        if not treffer:
            return None
        return max(treffer, key=lambda j: j["geplant"] or datetime.min.replace(tzinfo=TZ))["id"]

    def jobs_am(self, wohnung: str, tag: date) -> list[dict]:
        return sorted((j for j in self._aktiv() if j["wohnung"] == wohnung
                       and j["geplant"] is not None and j["geplant"].date() == tag),
                      key=lambda j: j["geplant"])

    def jobs_von(self, wer: str, tag: date) -> list[dict]:
        return sorted((j for j in self._aktiv() if wer and wer in j["wer"]
                       and j["geplant"] is not None and j["geplant"].date() == tag),
                      key=lambda j: j["geplant"])

    def dauer_median(self, wohnung: str) -> timedelta | None:
        """Median von `fertig − geplant` über abgeschlossene Abreise-Reinigungen."""
        dauern = [j["fertig"] - j["geplant"] for j in self._jobs.values()
                  if j["wohnung"] == wohnung and j["status"] == FERTIG and self.ist_abreise(j)
                  and j["fertig"] is not None and j["geplant"] is not None
                  and j["fertig"] > j["geplant"]]
        if not dauern:
            return None
        return statistics.median(sorted(dauern))

    # --- Ändern ---------------------------------------------------------

    def verschieben(self, job_id: str, neu: datetime) -> datetime | None:
        """Setzt die geplante Zeit, gibt die alte zurück."""
        job = self._jobs[job_id]
        alt = job["geplant"]
        job["geplant"] = _zeit(neu)
        return alt

    def streichen(self, job_id: str) -> None:
        job = self._jobs[job_id]
        if job["status"] == GESTRICHEN:
            raise ValueError(f"Auftrag {job_id} ist schon gestrichen")
        self._vorher[job_id] = job["status"]
        job["status"] = GESTRICHEN

    def wiederherstellen(self, job_id: str) -> None:
        job = self._jobs[job_id]
        if job["status"] != GESTRICHEN:
            raise ValueError(f"Auftrag {job_id} ist nicht gestrichen")
        job["status"] = self._vorher.pop(job_id, "not_started")

    def anlegen(self, wohnung: str, zeit: datetime, res: str | None, wer: str = "",
                art: str = "housekeeping") -> str:
        self._neu += 1
        job_id = f"J-NEU-{self._neu}"
        self._jobs[job_id] = {
            "id": job_id, "wohnung": wohnung, "res": res or None, "art": art,
            "name": "", "status": "not_started", "geplant": _zeit(zeit), "fertig": None,
            "wer": wer or "", "notiz": "",
        }
        return job_id

    def fertig_melden(self, job_id: str, zeit: datetime) -> None:
        job = self._jobs[job_id]
        job["status"] = FERTIG
        job["fertig"] = _zeit(zeit)
