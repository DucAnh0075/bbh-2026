"""In-memory overlay for changes made during calls. Owner: Team B.

The Arbio JSON files are never written. Everything a call changes (cleaning moved, check-out moved, lock opened,
access code extended, equipment status, Lexikon notes, new jobs) lives here, and `app.arbio.store` reads through it.
`reset()` clears it (tests, a fresh demo run). Every change is also appended to `STATE.log` with time and source.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from app.sim.clock import now_iso


@dataclass
class Overlay:
    # jobId -> {"scheduledTime": "12:00", "scheduledDate": ..., "assignees": [...], "notes": ...}
    job_changes: dict[Any, dict[str, Any]] = field(default_factory=dict)
    # new jobs created during calls (same shape as cleaning_and_repairs.json rows)
    new_jobs: list[dict[str, Any]] = field(default_factory=list)
    # reservationId -> {"checkOutTime": "12:00"} / {"checkInTime": "13:00"}
    reservation_changes: dict[str, dict[str, Any]] = field(default_factory=dict)
    # smartLockId -> {"status": ..., "lockState": ..., "batteryLevel": ..., "lastSeenAt": ...}
    device_changes: dict[str, dict[str, Any]] = field(default_factory=dict)
    # reservationId -> new validUntil (ISO) for all its access codes (late check-out)
    code_valid_until: dict[str, str] = field(default_factory=dict)
    # equipment resourceId -> {"status": ..., "statusNote": ...}
    equipment_changes: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Lexikon notes added during calls: {"id", "unit_id", "text", "source", "at"}
    lexikon_notes: list[dict[str, Any]] = field(default_factory=list)
    # audit trail of every change
    log: list[dict[str, Any]] = field(default_factory=list)

    def _log(self, kind: str, target: str, change: dict[str, Any], source: str) -> None:
        self.log.append({"at": now_iso(), "kind": kind, "target": target, "change": change, "source": source})

    def move_job(self, job_id: Any, source: str = "agent", **fields: Any) -> None:
        self.job_changes.setdefault(job_id, {}).update(fields)
        self._log("job", str(job_id), fields, source)

    def add_job(self, job: dict[str, Any], source: str = "agent") -> dict[str, Any]:
        job = {"jobId": "new-" + uuid.uuid4().hex[:8], "status": "not_started", "statusName": "Not Started",
               "finishedAt": None, "assignees": [], "notes": None, "reservationResourceId": None,
               "createdDuringCall": True, **job}
        self.new_jobs.append(job)
        self._log("new_job", job["jobId"], {"name": job.get("name")}, source)
        return job

    def change_reservation(self, reservation_id: str, source: str = "agent", **fields: Any) -> None:
        self.reservation_changes.setdefault(reservation_id, {}).update(fields)
        self._log("reservation", reservation_id, fields, source)

    def change_device(self, device_id: str, source: str = "agent", **fields: Any) -> None:
        self.device_changes.setdefault(device_id, {}).update(fields)
        self._log("device", device_id, fields, source)

    def extend_codes(self, reservation_id: str, valid_until: str, source: str = "agent") -> None:
        self.code_valid_until[reservation_id] = valid_until
        self._log("access_code", reservation_id, {"validUntil": valid_until}, source)

    def change_equipment(self, equipment_id: str, status: str, note: str | None, source: str = "agent") -> None:
        self.equipment_changes[equipment_id] = {"status": status, "statusNote": note}
        self._log("equipment", equipment_id, {"status": status, "statusNote": note}, source)

    def add_lexikon_note(self, unit_id: str | None, text: str, source: str = "agent") -> dict[str, Any]:
        note = {"id": "lex-" + uuid.uuid4().hex[:8], "unit_id": unit_id, "text": text, "source": source,
                "at": now_iso()}
        self.lexikon_notes.append(note)
        self._log("lexikon", unit_id or "-", {"text": text}, source)
        return note


STATE = Overlay()


def reset() -> None:
    """Forget every change made during calls."""
    STATE.__init__()  # keep the same object so `from app.arbio.state import STATE` stays valid
