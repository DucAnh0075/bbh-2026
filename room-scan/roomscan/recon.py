"""LingBot-Map on the Mac GPU: frames in, coloured point cloud and camera poses out.

The model is unchanged. Only the plumbing differs from the CUDA demo: device MPS, PyTorch SDPA attention instead of
FlashInfer, the trunk in float16 and the heads in float32 (as on CUDA). Output is written in three.js coordinates
(x right, y up, camera looking along −z), so the viewer needs no conversion.
"""

import json
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")  # an op MPS lacks runs on the CPU instead of failing

import numpy as np
import torch

from roomscan import LINGBOT_DIR, MODEL_PATH

sys.path.insert(0, str(LINGBOT_DIR))
from lingbot_map.utils.load_fn import load_and_preprocess_images  # noqa: E402
from lingbot_map.utils.pose_enc import pose_encoding_to_extri_intri  # noqa: E402

FLIP = np.diag([1.0, -1.0, -1.0])  # OpenCV (y down, z forward) ↔ three.js (y up, z back)
MAX_POINTS = 800_000
CONF_PERCENTILE = 45.0  # drop the least confident share of points
SCALE_FRAMES = 8

_model = None
_lock = threading.Lock()


def device() -> torch.device:
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def load_model(model_path: Path = MODEL_PATH):
    """Build the streaming model once per process and keep it."""
    global _model
    with _lock:
        if _model is not None:
            return _model
        if not model_path.exists():
            raise FileNotFoundError(f"Modell fehlt: {model_path} (setup.sh lädt es herunter)")
        from lingbot_map.models.gct_stream import GCTStream

        model = GCTStream(
            img_size=518,
            patch_size=14,
            enable_3d_rope=True,
            max_frame_num=1024,
            kv_cache_sliding_window=64,
            kv_cache_scale_frames=SCALE_FRAMES,
            kv_cache_cross_frame_special=True,
            kv_cache_include_scale_frames=True,
            use_sdpa=True,  # FlashInfer is CUDA-only
            camera_num_iterations=4,
        )
        ckpt = torch.load(model_path, map_location="cpu", weights_only=False)
        model.load_state_dict(ckpt.get("model", ckpt), strict=False)
        del ckpt
        model.eval()
        dev = device()
        if dev.type != "cpu":
            model.aggregator = model.aggregator.to(dtype=torch.float16)  # heads stay float32
        _model = model.to(dev)
        return _model


def gpu_memory_gb() -> float:
    if torch.backends.mps.is_available():
        return torch.mps.driver_allocated_memory() / 1e9
    if torch.cuda.is_available():
        return torch.cuda.max_memory_allocated() / 1e9
    return 0.0


def reconstruct(frame_paths: list[Path], out_dir: Path) -> dict:
    """Run LingBot-Map over the frames; write scan.ply and cameras.json into out_dir; return the stats."""
    model = load_model()
    dev = next(model.parameters()).device
    t0 = time.time()
    images = load_and_preprocess_images([str(p) for p in frame_paths], mode="crop", image_size=518, patch_size=14)
    n = images.shape[0]
    keyframe_interval = (n + 319) // 320 if n > 320 else 1
    with _lock, torch.no_grad(), torch.amp.autocast(dev.type, dtype=torch.float16, enabled=dev.type != "cpu"):
        pred = model.inference_streaming(images, num_scale_frames=min(SCALE_FRAMES, n - 1),
                                         keyframe_interval=keyframe_interval, output_device=torch.device("cpu"))
    if dev.type == "mps":
        torch.mps.synchronize()
    seconds = time.time() - t0
    peak = gpu_memory_gb()

    c2w, intr = pose_encoding_to_extri_intri(pred["pose_enc"], images.shape[-2:])  # camera head gives C2W
    c2w = c2w[0].float().numpy()  # S,3,4
    intr = intr[0].float().numpy()  # S,3,3
    depth = pred["depth"][0, ..., 0].float().numpy()  # S,H,W
    conf = pred["depth_conf"][0].float().numpy()  # S,H,W
    colors = (images.permute(0, 2, 3, 1).numpy() * 255).clip(0, 255).astype(np.uint8)  # S,H,W,3
    del pred
    if dev.type == "mps":
        torch.mps.empty_cache()

    points, cols = _points(depth, conf, c2w, intr, colors)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_ply(out_dir / "scan.ply", points, cols)

    h, w = depth.shape[1:]
    cameras = []
    for i in range(n):
        rot = FLIP @ c2w[i, :, :3] @ FLIP
        pos = FLIP @ c2w[i, :, 3]
        fov = float(np.degrees(2 * np.arctan(h / (2 * intr[i, 1, 1]))))
        cameras.append({"frame": i, "position": pos.round(5).tolist(), "rotation": rot.round(5).tolist(),
                        "fov": round(fov, 2)})
    center = np.median(points, axis=0) if len(points) else np.zeros(3)
    (out_dir / "cameras.json").write_text(json.dumps({"cameras": cameras, "center": center.round(5).tolist(),
                                                     "image_size": [w, h]}))
    stats = {"frames": n, "seconds": round(seconds, 1), "frames_per_second": round(n / seconds, 2),
             "gpu_memory_gb": round(peak, 2), "points": int(len(points)), "device": dev.type}
    (out_dir / "recon.json").write_text(json.dumps(stats, indent=2))
    return stats


def _points(depth, conf, c2w, intr, colors):
    """Unproject every frame's depth with its pose, keep the confident points, at most MAX_POINTS in all."""
    s, h, w = depth.shape
    threshold = np.percentile(conf[:, ::4, ::4], CONF_PERCENTILE)
    per_frame = MAX_POINTS // s
    u, v = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    rng = np.random.default_rng(0)
    all_pts, all_cols = [], []
    for i in range(s):
        keep = (conf[i] >= threshold) & (depth[i] > 0) & np.isfinite(depth[i])
        idx = np.flatnonzero(keep)
        if len(idx) > per_frame:
            idx = rng.choice(idx, per_frame, replace=False)
        z = depth[i].ravel()[idx]
        fx, fy, cx, cy = intr[i, 0, 0], intr[i, 1, 1], intr[i, 0, 2], intr[i, 1, 2]
        cam = np.stack([(u.ravel()[idx] - cx) / fx * z, (v.ravel()[idx] - cy) / fy * z, z], axis=1)
        world = cam @ c2w[i, :, :3].T + c2w[i, :, 3]
        all_pts.append(world @ FLIP.T)
        all_cols.append(colors[i].reshape(-1, 3)[idx])
    return np.concatenate(all_pts).astype(np.float32), np.concatenate(all_cols)


def _write_ply(path: Path, points: np.ndarray, colors: np.ndarray) -> None:
    header = ("ply\nformat binary_little_endian 1.0\n"
              f"element vertex {len(points)}\n"
              "property float x\nproperty float y\nproperty float z\n"
              "property uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n")
    data = np.empty(len(points), dtype=[("p", "<f4", 3), ("c", "u1", 3)])
    data["p"], data["c"] = points, colors
    with open(path, "wb") as f:
        f.write(header.encode())
        f.write(data.tobytes())
