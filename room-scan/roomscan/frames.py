"""Frames from a phone video: the sharpest picture of every short stretch, upright, at most MAX_SIDE pixels."""

from pathlib import Path

import cv2
import numpy as np

MAX_SIDE = 1280
FACES = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")


def sharpness(image: np.ndarray) -> float:
    """Variance of the Laplacian on a small grey copy: high for crisp edges, low for motion blur."""
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = grey.shape
    scale = 320 / max(h, w)
    if scale < 1:
        grey = cv2.resize(grey, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(grey, cv2.CV_64F).var())


def _fit(image: np.ndarray, max_side: int) -> np.ndarray:
    h, w = image.shape[:2]
    if max(h, w) <= max_side:
        return image
    scale = max_side / max(h, w)
    return cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)


def extract(video: Path, out_dir: Path, per_second: float = 3.0, max_frames: int = 300,
            min_frames: int = 24) -> list[Path]:
    """Split the video into equal stretches and keep the sharpest frame of each.

    About `per_second` frames per second of video, never more than `max_frames` (LingBot-Map is trained on up to
    320 views) and at least `min_frames` when the video has that many frames.
    """
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError("Video lässt sich nicht öffnen")
    turn = _upright(cap)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        raise ValueError("Video enthält keine Bilder")
    wanted = int(round(total / fps * per_second))
    wanted = max(min(min_frames, total), min(max_frames, wanted))
    edges = np.linspace(0, total, wanted + 1).astype(int)

    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    stretch, best, best_score, index = 0, None, -1.0, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if turn is not None:
            frame = cv2.rotate(frame, turn)
        while stretch < wanted and index >= edges[stretch + 1]:
            if best is not None:
                paths.append(_save(best, out_dir, len(paths)))
            stretch, best, best_score = stretch + 1, None, -1.0
        if stretch >= wanted:
            break
        score = sharpness(frame)
        if score > best_score:
            best, best_score = frame, score
        index += 1
    if best is not None and stretch < wanted:
        paths.append(_save(best, out_dir, len(paths)))
    cap.release()
    if len(paths) < 8:
        raise ValueError(f"Nur {len(paths)} Bilder im Video, für einen Scan braucht es mindestens 8")
    return paths


def _upright(cap: cv2.VideoCapture) -> int | None:
    """Make frames come out upright. Phones film sideways and store the turn as metadata; OpenCV 4.11 reads it but
    leaves it unapplied unless asked. Returns a cv2.rotate code when the backend can't do it, else None."""
    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
    if cap.get(cv2.CAP_PROP_ORIENTATION_AUTO) == 1:
        return None
    degrees = int(round(cap.get(cv2.CAP_PROP_ORIENTATION_META))) % 360  # clockwise turn needed to display
    return {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(degrees)


def _save(frame: np.ndarray, out_dir: Path, number: int) -> Path:
    path = out_dir / f"{number:04d}.jpg"
    cv2.imwrite(str(path), _fit(frame, MAX_SIDE), [cv2.IMWRITE_JPEG_QUALITY, 90])
    return path


def blur_faces(image: np.ndarray) -> np.ndarray:
    """Blur every face (a mirror can show the cleaner) before a picture leaves the Mac."""
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    out = image.copy()
    for x, y, w, h in FACES.detectMultiScale(grey, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40)):
        pad = int(0.25 * max(w, h))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(out.shape[1], x + w + pad), min(out.shape[0], y + h + pad)
        out[y0:y1, x0:x1] = cv2.GaussianBlur(out[y0:y1, x0:x1], (0, 0), sigmaX=max(w, h) / 4)
    return out
