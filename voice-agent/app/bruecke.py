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
import re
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


_ECHT: Any | None = None
_ECHT_FEHLER: str | None = None


def echt() -> Any | None:
    """Die echte Pipeline-Quelle (eine je Prozess), oder None, wenn das Backend fehlt oder nicht startet."""
    global _ECHT, _ECHT_FEHLER
    with _QUELLE_LOCK:
        if _ECHT is None and _ECHT_FEHLER is None:
            try:
                from app.bruecke_echt import Echt

                _ECHT = Echt()
            except Exception as e:  # noqa: BLE001  ohne Backend bleibt der Beispielmodus, die Tools arbeiten wie bisher
                _ECHT_FEHLER = f"{type(e).__name__}: {e}"
                log.warning("Pipeline nicht verfügbar, Beispielmodus/alter Weg: %s", _ECHT_FEHLER)
        return _ECHT


def setze_echt(quelle_: Any | None) -> None:
    """Tests und Neustart: eine (Attrappen-)Quelle einsetzen oder mit None neu bauen lassen."""
    global _ECHT, _ECHT_FEHLER
    with _QUELLE_LOCK:
        _ECHT, _ECHT_FEHLER = quelle_, None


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
                  "fehler_echt": _ECHT_FEHLER, "vertrag": "backend/docs/INTEGRATION.md §5"})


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


def _welt() -> Any:
    q = quelle()
    p = getattr(q, "p", None)
    if p is None or not hasattr(p, "welt"):
        raise Fehler("Wohnungen gibt es nur mit echter Pipeline und Datenpaket", 404)
    from app.bruecke_welt import welt_daten  # noqa: PLC0415

    with q.lock:
        return welt_daten(p)


@router.get("/welt")
def api_welt() -> JSONResponse:
    """Reiter „Wohnungen“: Lexikon je Wohnung, Personen, Postfach, Situationen S01–S14. 404 im Beispielmodus."""
    return _lesen(_welt)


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
    """Demo auf Start. Optionaler Body `{"vorlauf": true}` (nur echt): Vorlauf mit Wächter-Funden."""
    try:
        body = await _body(request) if (await request.body()).strip() else {}
    except Fehler as e:
        return _json({"fehler": e.text}, e.status)
    return _aendern(lambda: quelle().zuruecksetzen(body))


def _szenario_quelle() -> Any:
    q = quelle()
    if not hasattr(q, "szenario"):
        raise Fehler("Szenario-Steuerung gibt es nur mit echter Pipeline", 404)
    return q


@router.get("/szenario")
def api_szenario_status() -> JSONResponse:
    """Demo-Steuerung: {name, schritt, gesamt, naechster, verfuegbar}. 404 im Beispielmodus (Knopf verstecken)."""
    return _lesen(lambda: _szenario_quelle().szenario_status())


@router.post("/szenario")
async def api_szenario(request: Request) -> JSONResponse:
    """{name, schritt: true, neu?: true}: Szenario laden (setzt die Demo zurück) und den nächsten Schritt spielen."""
    try:
        q = _szenario_quelle()
    except Fehler as e:
        return _json({"fehler": e.text}, e.status)
    return await _post(request, lambda _q, b: q.szenario(b))


# ---------------------------------------------------------------------------------------------------- Hinweg (Tools)
#
# Die Tools in app/brain/tools.py rufen diese Funktionen. Sie geben None zurück, wenn die Brücke nicht aktiv ist
# (PIPELINE=aus, kein Backend) oder das Anliegen in der Pipeline (noch) nicht abbildbar ist: dann nimmt das Tool den
# alten Weg, nichts geht verloren. Ein Fehler der Brücke bricht nie ein Tool ab.

import importlib.util  # noqa: E402
import re  # noqa: E402

# Job-Art des Tools -> Fallart. key_return / deliver_item sind (vor Fassung 4) nicht abbildbar: alter Weg.
JOB_FALLART = {"repair": "defekt", "battery": "defekt", "replace_item": "defekt", "extra_cleaning": "nicht_sauber"}

# Stichworte -> Symptom (Vertrag V2/V9). Reihenfolge zählt: Akku vor Schloss, Rauchmelder vor Gerät.
SYMPTOM_WORTE: list[tuple[str, str, str]] = [
    (r"rauch|smoke|melder|detector", "rauchmelder", "geraet_defekt"),
    (r"dusch|shower|mischbatterie|armatur", "dusche_defekt", "geraet_defekt"),
    (r"\bbatter|\bakku", "schloss_akku", "geraet_defekt"),
    (r"warm ?wasser|hot water|kaltes? wasser|cold water", "kein_warmwasser", "kein_warmwasser"),
    (r"therme|gas boiler|boiler", "therme_stoerung", "therme_stoerung"),
    (r"heiz|heating|radiator", "keine_heizung", "keine_heizung"),
    (r"gasgeruch|gas smell|smell of gas", "gasgeruch", "gasgeruch"),
    (r"leck|leak|wasserschaden|flood|water from|wasser von", "wasserschaden", "wasserschaden"),
    (r"strom|power|electric|sicherung|fuse", "kein_strom", "kein_strom"),
    (r"\bwc\b|toilet|toilette|klo", "kein_wc", "kein_wc"),
    (r"internet|wifi|wi-fi|wlan|router", "kein_internet", "kein_internet"),
    (r"schimmel|mould|mold", "schimmel", "schimmel"),
    (r"abfluss|drain|clog|verstopf", "abfluss_verstopft", "abfluss_verstopft"),
    (r"schloss|lock|keypad|tür|door", "kein_zugang", "kein_zugang"),
]
OBJEKT = {
    "rauchmelder": "geraet:Smoke detector",
    "dusche_defekt": "geraet:Shower",
    "kein_internet": "geraet:WiFi",
    "abfluss_verstopft": "geraet:Drain",
    "kein_wc": "geraet:Toilet",
    "schloss_akku": "zugang:apartment_door",
    "kein_zugang": "zugang:apartment_door",
    "zugang_fehlgeschlagen": "zugang:apartment_door",
}


def _geraet_hinweis(text: str, kind: str = "") -> tuple[str | None, list[list[str]]]:
    """Erkennt spezifische Geräte (Fernseher / replace_item -> Lager-Ersatz; Fenster -> Handwerker + Termin)."""
    if re.search(r"fernseher|\btv\b|television", text, re.I):
        # Der Ersatz-Fernseher steht im Lager: die Pipeline prüft zuerst den Bestand (0 € statt Kauf/Handwerker).
        return "geraet:TV", [["teil_noetig", "Fernseher"]]
    if re.search(r"fenster|window", text, re.I):
        return "geraet:Window", [["termin_gebucht", "ja"]]
    return None, []
TRADE_SYMPTOM = {"plumbing": "wasserschaden", "electric": "kein_strom", "heating": "keine_heizung",
                 "locksmith": "kein_zugang"}


def aktiv() -> Any | None:
    """Die echte Quelle, wenn PIPELINE=an und das Backend läuft; sonst None (alter Weg)."""
    return echt() if an() else None


def _symptome() -> set[str]:
    try:
        from pipeline.modell import SYMPTOME

        return set(SYMPTOME)
    except Exception:  # noqa: BLE001
        return set()


def symptom_aus(text: str, ersatz: str = "geraet_defekt") -> str:
    """Symptom aus dem Text eines Tools; F4-Symptome nur, wenn das Backend sie schon kennt."""
    bekannt = _symptome()
    for muster, symptom, rueckfall in SYMPTOM_WORTE:
        if re.search(muster, text, re.I):
            return symptom if symptom in bekannt or not bekannt else rueckfall
    return ersatz


def _workflow_da(fallart: str) -> bool:
    try:
        return importlib.util.find_spec(f"pipeline.workflows.{fallart}") is not None
    except (ImportError, ValueError):
        return False


def _sicher(fn: Callable[[], Any]) -> Any | None:
    try:
        return fn()
    except Exception:  # noqa: BLE001  die Brücke darf ein Gespräch nie stören
        log.exception("Brücke: Hinweg fehlgeschlagen, alter Weg")
        return None


def _melden(ctx: Any, verstanden: dict[str, Any], text: str) -> dict[str, Any] | None:
    e = aktiv()
    if e is None:
        return None
    r = _sicher(lambda: e.melden(ctx, verstanden, text, HUB.senden))
    return r if r and r.get("abgebildet") else None


def auftrag(ctx: Any, kind: str, title: str, priority: str, details: str = "",
            trade: str | None = None) -> dict[str, Any] | None:
    """_create_job -> vorverstandenes Signal (Defekt oder Nicht sauber)."""
    fallart = JOB_FALLART.get(kind)
    if aktiv() is None or fallart is None or not _workflow_da(fallart):
        return None
    text = f"{title}. {details}".strip(". ").strip()
    zugang = _akku_zugang(ctx, kind, f"{title} {details}")
    if zugang is not None:
        return _melden(ctx, zugang, text)
    verstanden = {"fallart": fallart, "symptom": symptom_aus(f"{title} {details}"),
                  "meldungen": [["defekt", "ja"]], "merkmale": ["notfall"] if priority == "urgent" else []}
    if fallart == "nicht_sauber":
        verstanden["symptom"] = "unsauber"
    if OBJEKT.get(verstanden["symptom"]):
        verstanden["_objekt"] = OBJEKT[verstanden["symptom"]]
    elif fallart == "defekt" and verstanden["symptom"] == "geraet_defekt":
        g_obj, g_meld = _geraet_hinweis(f"{title} {details}", kind)
        if g_obj:
            verstanden["_objekt"] = g_obj
            verstanden["meldungen"] += g_meld
    return _melden(ctx, verstanden, text)


def _akku_zugang(ctx: Any, kind: str, text: str) -> dict[str, Any] | None:
    """Batterie im Türschloss (Gast ist schon drin): Akkustand an den Zugang-Workflow (Spec §23), damit
    `objektbetreuung/batterien/<schloss>` mit Frist vor der nächsten Ankunft entsteht. Kein `defekt=ja`: das hieße
    „Gast steht draußen“ und löste Aufschließen und eine falsche Nachricht aus. Rauchmelder-Batterien nicht."""
    e = aktiv()
    if e is None or kind != "battery" or symptom_aus(text) != "schloss_akku" or not _workflow_da("zugang"):
        return None
    schloss = _sicher(lambda: e.schloss_mit_wenig_akku(ctx.unit_id))
    if not schloss:
        return None
    sid, prozent = schloss
    m = re.search(r"(\d{1,2})\s?%", text)
    akku = prozent if prozent is not None else (int(m.group(1)) if m else 5)
    return {"fallart": "zugang", "symptom": "schloss_akku", "meldungen": [["akku_prozent", str(akku), sid]],
            "_objekt": "zugang:apartment_door"}


def notfall(ctx: Any, args: dict[str, Any]) -> dict[str, Any] | None:
    """handle_emergency -> Defekt (oder Haus-Vorgang, sobald es den Workflow gibt), Gefahr bei Lebensgefahr."""
    if aktiv() is None:
        return None
    what = args.get("what") or "emergency"
    trade = args.get("trade") or "other"
    symptom = symptom_aus(what, TRADE_SYMPTOM.get(trade, "geraet_defekt"))
    gebaeude = bool(args.get("building_wide")) and _workflow_da("gebaeude")
    meldungen = [["defekt", "ja"]] + ([["gefahr", "ja"]] if args.get("danger_to_life") else [])
    if gebaeude:
        # Ganzes Haus betroffen: die anderen Gäste im Haus sofort fragen, ob es bei ihnen auch so ist
        meldungen.append(["proaktiv_geprueft", "ja"])
    verstanden: dict[str, Any] = {"fallart": "gebaeude" if gebaeude else "defekt", "symptom": symptom,
                                  "meldungen": meldungen, "merkmale": ["notfall"]}
    if not gebaeude and OBJEKT.get(symptom):
        verstanden["_objekt"] = OBJEKT[symptom]
    return _melden(ctx, verstanden, what)


def benachrichtigung(ctx: Any, role: str, message: str, trade: str | None = None) -> dict[str, Any] | None:
    """notify_person -> Vorgang in der Pipeline (z. B. Hausverwaltung bei zentraler Heizung, Technik, Reinigung)."""
    if aktiv() is None or not getattr(ctx, "unit_id", None):
        return None
    if role == "building_management":
        fallart = "gebaeude" if _workflow_da("gebaeude") else "defekt"
        symptom = symptom_aus(message, TRADE_SYMPTOM.get(trade or "", "keine_heizung"))
        meldungen = [["umfang_bestaetigt", "ja"], ["defekt", "ja"]] if fallart == "gebaeude" else [["defekt", "ja"]]
        return _melden(ctx, {"fallart": fallart, "symptom": symptom, "meldungen": meldungen}, message)
    if role == "cleaning" and _workflow_da("nicht_sauber"):
        return _melden(ctx, {"fallart": "nicht_sauber", "symptom": "unsauber", "meldungen": [["defekt", "ja"]]},
                       message)
    if role in ("technician", "field_ops", "property_management"):
        ersatz = TRADE_SYMPTOM.get(trade or "", "geraet_defekt")
        if trade == "plumbing":
            # Nur handle_emergency setzt plumbing ohne Stichwort auf wasserschaden; ein normaler Techniker-Auftrag
            # (z. B. Armatur/Mischbatterie) ist ohne Leck-Stichwort kein Wasserschaden.
            ersatz = "geraet_defekt"
        symptom = symptom_aus(message, ersatz)
        verstanden: dict[str, Any] = {"fallart": "defekt", "symptom": symptom, "meldungen": [["defekt", "ja"]]}
        if OBJEKT.get(symptom):
            verstanden["_objekt"] = OBJEKT[symptom]
        elif symptom == "geraet_defekt":
            g_obj, g_meld = _geraet_hinweis(message)
            if g_obj:
                verstanden["_objekt"] = g_obj
                verstanden["meldungen"] += g_meld
        return _melden(ctx, verstanden, message)
    return None


_SICHERHEITSRELEVANT = frozenset({
    "therme_stoerung", "gasgeruch", "wasserschaden", "schimmel", "kein_strom", "rauchmelder",
})


def abschluss(ctx: Any, fix_confirmed: bool, guest_confirmed: bool, summary: str,
              self_resolved: bool = False) -> None:
    """confirm_resolution -> Fakten des Gastes an jeden Vorgang des Anrufs (und bei Folge-Chat/Entwarnung
    auch an offene Vorgänge derselben Buchung/Wohnung, Spec §13 `doch_heile`, §17.10, R40):
    * Vorgang `geloest` und Gast bestätigt -> `gast_bestaetigt=ja` (dann `erledigt`).
    * Gast entwarnt später selbst (`self_resolved` oder Folge-Chat nach früherem Anruf) bei nicht
      sicherheitsrelevantem Defekt -> `defekt=nein` (Saga-Rückbau: Auftrag zurück, Obligo gegengebucht);
      bei `gebaeude` -> `gebaeude_behoben=ja`.
    * Im selben Anruf oder bei sicherheitsrelevantem Defekt mit offenem Auftrag -> `symptom_beendet=ja`
      (Stufe 1, der Auftrag bleibt: z. B. Rauchmelder abgenommen, Piepen weg, Tausch steht noch aus).
    * Sonst bei bestätigter Lösung ohne offenen Auftrag -> `defekt=nein`."""
    e = aktiv()
    if e is None or not guest_confirmed:
        return
    from app import bruecke_json as bj

    anruf_vids = list(e.vorgaenge_des_anrufs(ctx.call_id))
    vids = list(anruf_vids)
    if self_resolved or not vids:
        finder = getattr(e, "vorgaenge_fuer_gast", None)
        if callable(finder):
            gast_vids = [
                vid for vid in finder(getattr(ctx, "reservation_id", None), getattr(ctx, "unit_id", None))
                if vid not in vids
            ]
            # Bei mehreren offenen Paket-Vorgängen (z. B. S06 Rauchmelder + Checkzeiten + neuer Dusch-Anruf)
            # gezielt nur passende Defekt-/Gebäude-Vorgänge treffen, nicht fremde Vorgänge schließen.
            p_vorgaenge = getattr(getattr(e, "p", None), "vorgaenge", {})
            kandidaten = [
                vid for vid in gast_vids
                if getattr(p_vorgaenge.get(vid), "fallart", None) in ("defekt", "gebaeude")
            ]
            if kandidaten:
                ziel_obj, _ = _geraet_hinweis(summary) if summary else (None, [])
                ziel_symptom = symptom_aus(summary, "") if summary else ""
                passend = [vid for vid in kandidaten if ziel_obj and getattr(p_vorgaenge.get(vid), "objekt", None) == ziel_obj]
                if not passend:
                    passend = [vid for vid in kandidaten if ziel_symptom and getattr(p_vorgaenge.get(vid), "symptom", None) == ziel_symptom]
                if passend:
                    vids.extend(passend)
                else:
                    # Sonst den zuletzt eröffneten nicht-sicherheitsrelevanten Defekt/Gebäude-Vorgang (typ. das vorherige Telefonat).
                    nicht_sicher = [vid for vid in kandidaten if getattr(p_vorgaenge.get(vid), "symptom", None) not in _SICHERHEITSRELEVANT]
                    vids.append((nicht_sicher or kandidaten)[-1])

    for vid in vids:
        vd = _sicher(lambda vid=vid: e.vorgang(vid))
        if not vd or vd["status"] == "erledigt":
            continue
        if vd["fallart"] not in ("defekt", "gebaeude", "nicht_sauber") and vd["status"] != "geloest":
            continue
        v_obj = getattr(getattr(e, "p", None), "vorgaenge", {}).get(vid)
        symptom = getattr(v_obj, "symptom", None)
        sicherheitsrelevant = symptom in _SICHERHEITSRELEVANT
        entwarnung = self_resolved or (vid not in anruf_vids)

        if vd["status"] == "geloest":
            fakt = ["gast_bestaetigt", "ja"]
        elif not fix_confirmed:
            continue
        elif entwarnung and vd["fallart"] == "gebaeude":
            fakt = ["gebaeude_behoben", "ja"]
        elif entwarnung and not sicherheitsrelevant and vd["fallart"] == "defekt":
            fakt = ["defekt", "nein"]
        elif any(t["aktion"] == "auftrag" and t["status"] in bj.OFFEN for t in bj.alle_tickets(vd["tickets"])):
            fakt = ["symptom_beendet", "ja"]
        else:
            fakt = ["defekt", "nein"]
        _sicher(lambda vid=vid, vd=vd, fakt=fakt: e.melden(
            ctx, {"fallart": vd["fallart"], "symptom": None, "meldungen": [fakt], "_vorgang": vid},
            f"Guest confirms: {summary}", HUB.senden))


def entschaedigung(ctx: Any, kind: str, amount_eur: float | None, nights: int | None,
                   reason: str) -> dict[str, Any] | None:
    """offer_goodwill (Geld) -> Anliegen `entschaedigung`: der Lead entscheidet den Betrag (Task 36, AI_POLICY: Geld
    gibt nie ein Tool frei). None, solange es den Workflow nicht gibt (dann alter Weg)."""
    if aktiv() is None or not _workflow_da("entschaedigung"):
        return None
    wert = "" if amount_eur in (None, "") else f"{float(amount_eur):.0f}"
    if kind == "refund" and nights:
        wert = f"{int(nights)} Nächte"
    verstanden = {"fallart": "sonstiges", "meldungen": [],
                  "_anliegen": [{"art": "entschaedigung", "gegenstand": kind, "wert": wert}]}
    return _melden(ctx, verstanden, f"Goodwill request ({kind}): {reason}")


def zusage(ctx: Any, art: str, wert: str) -> None:
    """Was der Agent dem Gast schon zugesagt hat (z. B. später Check-out 12:00) als Zusage melden, damit die Pipeline
    sie überwacht (§19). Nur, wenn es den Workflow gibt; das Tool hat die Zusage schon selbst umgesetzt."""
    if aktiv() is None or not _workflow_da("zusage"):
        return
    e = aktiv()
    _sicher(lambda: e.melden(ctx, {"fallart": "sonstiges", "meldungen": [],
                                   "_zusagen": [{"art": art, "wert": wert, "abteilung": "gaestekommunikation"}]},
                             f"Promised to the guest: {art} {wert}", HUB.senden))


def storno(ctx: Any, reason: str) -> dict[str, Any] | None:
    """cancel_stay: der Gast reist vorzeitig ab. Jeder offene Defekt-Vorgang des Gastes erfährt
    `storno_zustimmung=ja` (Bezug Reservierung); die Pipeline wählt dann den Storno-Weg: Buchung verkürzen, Restnächte
    erstatten, Wohnung sperren, Eilauftrag zurück, Reparatur bis zur nächsten Anreise. Ohne Defekt-Vorgang geht der
    Wunsch als Anliegen `storno` an die Gastgeschichte. None ohne Pipeline."""
    e = aktiv()
    if e is None or not ctx.reservation_id:
        return None
    vids = [vid for vid in (_sicher(lambda: e.vorgaenge_fuer_gast(ctx.reservation_id, ctx.unit_id)) or [])
            if (_sicher(lambda vid=vid: e.vorgang(vid)) or {}).get("fallart") in ("defekt", "gebaeude")]
    weg_vorher = {vid: ((_sicher(lambda vid=vid: e.vorgang(vid)) or {}).get("weg") or {}).get("aktuell") for vid in vids}
    for vid in vids:
        _sicher(lambda vid=vid: e.melden(
            ctx, {"fallart": "defekt", "symptom": None, "meldungen": [["storno_zustimmung", "ja", ctx.reservation_id]],
                  "_vorgang": vid}, f"Guest cancels the stay and leaves early: {reason}", HUB.senden))
    if not vids:
        _melden(ctx, {"fallart": "sonstiges", "meldungen": [],
                      "_anliegen": [{"art": "storno", "gegenstand": "aufenthalt", "wert": ""}]},
                f"Guest cancels the stay and leaves early: {reason}")
        return {"vorgaenge": [], "erstattung_eur": None, "naechte": None, "abreise": None}
    out: dict[str, Any] = {"vorgaenge": vids, "erstattung_eur": None, "naechte": None, "abreise": None,
                           "eilauftrag_abgesagt": False}
    for vid in vids:
        vd = _sicher(lambda vid=vid: e.vorgang(vid)) or {}
        if (vd.get("weg") or {}).get("aktuell") != "storno_angebot":
            continue
        for t in _alle_tickets(vd.get("tickets") or []):
            tid = str(t.get("id") or "")
            if "/gaesteservice/erstattung/" in tid:
                out["erstattung_eur"] = t.get("betrag_eur")
                m = re.search(r"(\d+)", str(t.get("ergebnis") or ""))
                out["naechte"] = int(m.group(1)) if m else None
            elif "/zentrale_planung/verkuerzen/" in tid:
                m = re.search(r"(\d{2}\.\d{2}\.)", str(t.get("ergebnis") or ""))
                out["abreise"] = m.group(1) if m else None
            elif "/handwerker/auftrag" in tid and t.get("status") not in ("zurueckgezogen",):
                out["reparatur_bis"] = t.get("frist")
        if weg_vorher.get(vid) == "reparatur_jetzt":  # only then there was an urgent visit today to cancel
            out["eilauftrag_abgesagt"] = True
    return out


def _alle_tickets(tickets: list[Any]) -> list[dict[str, Any]]:
    """Tickets eines Vorgangs flach (auch Kinder)."""
    flach: list[dict[str, Any]] = []
    for t in tickets:
        if isinstance(t, dict):
            flach.append(t)
            flach += _alle_tickets(t.get("kinder") or [])
    return flach


def umzug(ctx: Any, neue_wohnung: str) -> None:
    """relocate_guest hat den Gast schon umgezogen (Voice-Welt): jeder offene Defekt-Vorgang des Anrufs erfährt
    `umzug_zustimmung=ja` (Bezug neue Wohnung) und `umgezogen=ja` (Bezug Reservierung), damit die Pipeline nicht
    weiter für die alte Wohnung plant (Hold, Umzugsangebot) und die Dringlichkeit neu rechnet."""
    e = aktiv()
    if e is None or not ctx.reservation_id:
        return
    for vid in e.vorgaenge_des_anrufs(ctx.call_id):
        vd = _sicher(lambda: e.vorgang(vid))
        if not vd or vd["fallart"] != "defekt" or vd["status"] == "erledigt":
            continue
        meldungen = [["umzug_zustimmung", "ja", neue_wohnung], ["umgezogen", "ja", ctx.reservation_id]]
        _sicher(lambda: e.melden(ctx, {"fallart": "defekt", "symptom": None, "meldungen": meldungen,
                                       "_vorgang": vid}, f"Guest moved to {neue_wohnung}", HUB.senden))


def gespiegelt(case_id: str) -> bool:
    """True, wenn der Fall einen Pipeline-Vorgang spiegelt (dann schließt ihn die Pipeline, nicht das Tool)."""
    e = aktiv()
    return bool(e) and e.spiegel.gespiegelt(case_id)
