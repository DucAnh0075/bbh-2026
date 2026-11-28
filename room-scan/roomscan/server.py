"""The Room Scan server: phone page to upload a video, a queue that works one scan at a time, a result page.

Run with `./start.command`. Listens in the WLAN so the phone can reach it; everyone in the same WLAN can.
"""

import json
import logging
import os
import queue
import shutil
import socket
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from roomscan import DATA_DIR, ROOT, check, frames

log = logging.getLogger("roomscan")
WEB = Path(__file__).resolve().parent / "web"
DATA_DIR.mkdir(parents=True, exist_ok=True)

jobs: "queue.Queue[str]" = queue.Queue()
state = {"model": "lädt", "model_error": None}


def _load_env() -> None:
    """API keys from room scan/.env, unless the environment already has them."""
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                if value.strip():
                    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _status(scan_id: str) -> dict:
    path = DATA_DIR / scan_id / "status.json"
    if not path.exists():
        raise HTTPException(404, "Scan nicht gefunden")
    return json.loads(path.read_text())


def _update(scan_id: str, **fields) -> None:
    path = DATA_DIR / scan_id / "status.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    data.update(fields, updated=time.time())
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    tmp.replace(path)


def _work(scan_id: str) -> None:
    from roomscan import recon

    folder = DATA_DIR / scan_id
    info = _status(scan_id)
    try:
        _update(scan_id, stage="bilder", message="Bilder aus dem Video holen")
        paths = frames.extract(folder / info["video"], folder / "frames")
        _update(scan_id, frames=len(paths))

        checking = None
        if check.provider():
            pool = ThreadPoolExecutor(1)  # the model checks the pictures while the GPU builds the 3D scan
            checking = pool.submit(check.check, paths, info["flat"], info.get("guests"), info.get("note", ""))
            pool.shutdown(wait=False)
        else:
            _update(scan_id, check_error="Kein API-Schlüssel in .env: Reinigungsprüfung übersprungen")

        _update(scan_id, stage="3d", message=f"3D-Scan aus {len(paths)} Bildern berechnen")
        stats = recon.reconstruct(paths, folder)
        _update(scan_id, recon=stats)

        if checking is not None:
            _update(scan_id, stage="pruefung", message="Reinigung wird geprüft")
            try:
                result = checking.result()
                (folder / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
                _update(scan_id, verdict=result["verdict"])
            except Exception as exc:  # the 3D scan stays useful without the check
                log.exception("check failed")
                _update(scan_id, check_error=f"Prüfung fehlgeschlagen: {exc}")
        _update(scan_id, stage="fertig", message="Fertig", finished=time.time())
        if os.environ.get("ROOMSCAN_KEEP_VIDEO") != "1":
            (folder / info["video"]).unlink(missing_ok=True)
    except Exception as exc:
        log.error("scan %s failed:\n%s", scan_id, traceback.format_exc())
        _update(scan_id, stage="fehler", message=str(exc))


def _worker() -> None:
    from roomscan import recon

    try:
        recon.load_model()
        state["model"] = "bereit"
    except Exception as exc:
        state["model"], state["model_error"] = "fehler", str(exc)
        log.exception("model failed to load")
    while True:
        scan_id = jobs.get()
        _work(scan_id)


@asynccontextmanager
async def _lifespan(_app):
    _load_env()
    for folder in sorted(DATA_DIR.iterdir()):  # scans cut off by a restart go back into the queue
        status = folder / "status.json"
        if status.exists() and json.loads(status.read_text()).get("stage") not in ("fertig", "fehler"):
            jobs.put(folder.name)
    threading.Thread(target=_worker, daemon=True).start()
    yield


app = FastAPI(title="Room Scan", lifespan=_lifespan)


@app.get("/")
def page_upload():
    return FileResponse(WEB / "upload.html")


@app.get("/scans/{scan_id}")
def page_scan(scan_id: str):
    _status(scan_id)
    return FileResponse(WEB / "scan.html")


@app.get("/api/health")
def health():
    return {"model": state["model"], "model_error": state["model_error"], "queue": jobs.qsize(),
            "check": check.provider()}


@app.post("/api/scans")
def create_scan(video: UploadFile = File(...), flat: str = Form(""), guests: int | None = Form(None),
                note: str = Form("")):
    scan_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    folder = DATA_DIR / scan_id
    folder.mkdir(parents=True)
    suffix = Path(video.filename or "video.mov").suffix.lower() or ".mov"
    with open(folder / f"video{suffix}", "wb") as f:
        shutil.copyfileobj(video.file, f, length=4 << 20)
    _update(scan_id, id=scan_id, flat=flat.strip()[:120], guests=guests, note=note.strip()[:500],
            video=f"video{suffix}", created=time.time(), stage="wartet", message="Wartet auf den Mac")
    jobs.put(scan_id)
    return {"id": scan_id}


@app.get("/api/scans")
def list_scans():
    items = []
    for folder in sorted(DATA_DIR.iterdir(), reverse=True)[:30]:
        status = folder / "status.json"
        if status.exists():
            data = json.loads(status.read_text())
            items.append({k: data.get(k) for k in ("id", "flat", "stage", "verdict", "created")})
    return items


@app.get("/api/scans/{scan_id}")
def get_scan(scan_id: str):
    data = _status(scan_id)
    folder = DATA_DIR / scan_id
    for name in ("check", "cameras"):
        path = folder / f"{name}.json"
        if path.exists():
            data[name] = json.loads(path.read_text())
    data["has_ply"] = (folder / "scan.ply").exists()
    data["queue_position"] = list(jobs.queue).index(scan_id) + 1 if scan_id in jobs.queue else 0
    return data


app.mount("/files", StaticFiles(directory=DATA_DIR), name="files")


def lan_address() -> str:
    """The Mac's address in the WLAN (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    port = int(os.environ.get("ROOMSCAN_PORT", "8000"))
    url = f"http://{lan_address()}:{port}"
    print(f"\n  Room Scan läuft.\n  Am Mac:      http://localhost:{port}\n  Am Handy:    {url}  (gleiches WLAN)\n")
    try:
        import qrcode

        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.print_ascii(invert=True)
    except ImportError:
        pass
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    main()
