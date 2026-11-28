"""Brücke Voice-Agent <-> Ticket-Pipeline (backend/). Owner: Session 2. Vertrag: backend/docs/INTEGRATION.md §2, §5.

Router `/api/pipeline/*` (am Voice-Server eingebunden):
  GET  /api/pipeline                 Modus (beispiel | echt) und Uhr
  GET  /vorgaenge                    Liste: id, titel, fallart, objekt, status, stufe, wohnung, gast, dringlichkeit,
                                     weg.aktuell, offene_tickets, freigaben_offen
  GET  /vorgang/{id}                 ein Vorgang vollständig (Form von backend/docs/api-beispiel/vorgang.json)
  GET  /abteilung/{name}             Tickets einer Abteilung/Person, flach, mit vorgang_id und vorgang_titel
  GET  /gast/{reservierung_id}       Gast-Sicht: vorgaenge (titel, status, naechster_schritt, naechstes_update),
                                     nachrichten (zeit, text, version)
  GET  /finanzen, /lager, /waechter, /protokoll?seit=n
  GET  /strom                        Server-Sent Events {"art": vorgang|ticket|protokoll|freigabe, "vorgang_id", ...}
  POST /signal, /ticket/erledigt|freigeben|ablehnen (ID im Body), /fakt, /uhr, /zuruecksetzen

Modus: `PIPELINE=an` und das Backend ist installiert -> echte Pipeline. Sonst (Standard `PIPELINE=aus`) liefert der
Router den Beispielmodus aus backend/docs/api-beispiel/, damit die Oberfläche immer eine laufende Adresse hat.
`PIPELINE_API=beispiel` erzwingt den Beispielmodus auch bei `PIPELINE=an`.
Fehler: {"fehler": text} mit 400/404. Keine Antwort enthält je einen Zugangscode.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from typing import Any, AsyncIterator, Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.bruecke_beispiel import Beispiel, Fehler

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/pipeline")

HEARTBEAT_SECONDS = 15.0


# ---------------------------------------------------------------------------------------------------- Schalter

def an() -> bool:
    """PIPELINE=an|aus (Standard aus). Bei aus arbeiten die Tools wie bisher."""
    return os.environ.get("PIPELINE", "aus").strip().lower() in ("an", "on", "1", "true", "ja")


_BEISPIEL: Beispiel | None = None
_QUELLE_LOCK = threading.RLock()


def beispiel() -> Beispiel:
    global _BEISPIEL
    with _QUELLE_LOCK:
        if _BEISPIEL is None:
            _BEISPIEL = Beispiel()
        return _BEISPIEL


def echt() -> Any | None:
    """Die echte Pipeline-Quelle, oder None (Backend nicht installiert / noch nicht verdrahtet)."""
    return None


def quelle() -> Any:
    if an() and os.environ.get("PIPELINE_API", "").strip().lower() != "beispiel":
        q = echt()
        if q is not None:
            return q
    return beispiel()


# ---------------------------------------------------------------------------------------------------- Strom

class Hub:
    """Verteilt Ereignisse an alle /strom-Verbindungen. Thread-sicher (Klicks und Tools laufen auch in Threads)."""

    def __init__(self) -> None:
        self._abos: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self._lock = threading.Lock()
        self._seq = 0

    def abonnieren(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._abos.append((asyncio.get_running_loop(), q))
        return q

    def abbestellen(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._abos = [(lp, x) for lp, x in self._abos if x is not q]

    @staticmethod
    def _rein(q: asyncio.Queue, e: dict[str, Any]) -> None:
        try:
            q.put_nowait(e)
        except asyncio.QueueFull:
            pass  # eine langsame Oberfläche verliert Ereignisse, statt ein Gespräch zu bremsen

    def senden(self, ereignisse: list[dict[str, Any]]) -> None:
        try:
            jetzt_loop = asyncio.get_running_loop()
        except RuntimeError:
            jetzt_loop = None
        with self._lock:
            abos = list(self._abos)
            fertig = []
            for e in ereignisse:
                self._seq += 1
                fertig.append({**e, "seq": self._seq})
        for loop, q in abos:
            if loop.is_closed():
                continue
            for e in fertig:
                if loop is jetzt_loop:
                    self._rein(q, e)
                else:
                    try:
                        loop.call_soon_threadsafe(self._rein, q, e)
                    except RuntimeError:
                        pass


HUB = Hub()


def _sse(e: dict[str, Any]) -> str:
    return f"id: {e.get('seq', '')}\nevent: {e.get('art', 'message')}\ndata: {json.dumps(e, ensure_ascii=False, default=str)}\n\n"


async def strom(once: bool = False, is_disconnected: Callable | None = None) -> AsyncIterator[str]:
    q = HUB.abonnieren()
    try:
        yield "retry: 2000\n\n"
        yield f": verbunden, modus {quelle().modus}\n\n"
        if once:
            return
        idle = 0.0
        while True:
            if is_disconnected is not None and await is_disconnected():
                return
            try:
                e = await asyncio.wait_for(q.get(), timeout=0.5)
            except asyncio.TimeoutError:
                idle += 0.5
                if idle >= HEARTBEAT_SECONDS:
                    idle = 0.0
                    yield ": ping\n\n"
                continue
            idle = 0.0
            yield _sse(e)
    finally:
        HUB.abbestellen(q)


# ---------------------------------------------------------------------------------------------------- Antworten

def _json(daten: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(daten, status_code=status, headers={"X-Pipeline-Modus": quelle().modus})


def _lesen(fn: Callable[..., Any], *args: Any) -> JSONResponse:
    try:
        return _json(fn(*args))
    except Fehler as e:
        return _json({"fehler": e.text}, e.status)
    except Exception as e:  # noqa: BLE001  die Oberfläche bekommt Text, der Server läuft weiter
        log.exception("pipeline-API Fehler")
        return _json({"fehler": f"{type(e).__name__}: {e}"}, 500)


def _aendern(fn: Callable[..., tuple[Any, list[dict[str, Any]]]], *args: Any) -> JSONResponse:
    try:
        antwort, ereignisse = fn(*args)
    except Fehler as e:
        return _json({"fehler": e.text}, e.status)
    except Exception as e:  # noqa: BLE001
        log.exception("pipeline-API Fehler")
        return _json({"fehler": f"{type(e).__name__}: {e}"}, 500)
    HUB.senden(ereignisse)
    return _json(antwort)


async def _body(request: Request) -> dict[str, Any]:
    try:
        daten = await request.json()
    except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as e:
        raise Fehler(f"kein gültiges JSON: {e}") from e
    if not isinstance(daten, dict):
        raise Fehler("JSON-Objekt erwartet")
    return daten


# ---------------------------------------------------------------------------------------------------- Adressen

@router.get("")
@router.get("/")
def api_status() -> JSONResponse:
    q = quelle()
    return _json({"modus": q.modus, "jetzt": q.jetzt().isoformat(), "pipeline_schalter": "an" if an() else "aus",
                  "vertrag": "backend/docs/INTEGRATION.md §5"})


@router.get("/vorgaenge")
def api_vorgaenge() -> JSONResponse:
    return _lesen(lambda: quelle().vorgaenge())


@router.get("/vorgang/{vid}")
def api_vorgang(vid: int) -> JSONResponse:
    return _lesen(lambda: quelle().vorgang(vid))


@router.get("/abteilung/{name}")
def api_abteilung(name: str) -> JSONResponse:
    return _lesen(lambda: quelle().abteilung(name))


@router.get("/gast/{reservierung_id}")
def api_gast(reservierung_id: str) -> JSONResponse:
    return _lesen(lambda: quelle().gast(reservierung_id))


@router.get("/finanzen")
def api_finanzen() -> JSONResponse:
    return _lesen(lambda: quelle().finanzen())


@router.get("/lager")
def api_lager() -> JSONResponse:
    return _lesen(lambda: quelle().lager())


@router.get("/waechter")
def api_waechter() -> JSONResponse:
    return _lesen(lambda: quelle().waechter())


@router.get("/protokoll")
def api_protokoll(seit: int = 0) -> JSONResponse:
    return _lesen(lambda: quelle().protokoll(seit))


@router.get("/strom")
async def api_strom(request: Request, once: bool = False) -> StreamingResponse:
    return StreamingResponse(strom(once, request.is_disconnected), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def _post(request: Request, fn: Callable[[Any, dict[str, Any]], tuple[Any, list]]) -> JSONResponse:
    try:
        body = await _body(request)
    except Fehler as e:
        return _json({"fehler": e.text}, e.status)
    return _aendern(lambda: fn(quelle(), body))


@router.post("/signal")
async def api_signal(request: Request) -> JSONResponse:
    return await _post(request, lambda q, b: q.signal(b))


@router.post("/ticket/{aktion}")
async def api_ticket(aktion: str, request: Request) -> JSONResponse:
    if aktion not in ("erledigt", "freigeben", "ablehnen"):
        return _json({"fehler": f"unbekannte Aktion {aktion}"}, 404)
    return await _post(request, lambda q, b: q.ticket(aktion, b))


@router.post("/fakt")
async def api_fakt(request: Request) -> JSONResponse:
    return await _post(request, lambda q, b: q.fakt(b))


@router.post("/uhr")
async def api_uhr(request: Request) -> JSONResponse:
    return await _post(request, lambda q, b: q.uhr(b))


@router.post("/zuruecksetzen")
async def api_zuruecksetzen(request: Request) -> JSONResponse:
    return _aendern(lambda: quelle().zuruecksetzen())
