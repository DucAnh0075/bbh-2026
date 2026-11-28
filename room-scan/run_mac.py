"""Room Scan without the server: a video or an image folder in, scan.ply + cameras.json (+ check.json) out.

  .venv/bin/python run_mac.py --video wohnung.mov --out data/test
  .venv/bin/python run_mac.py --images lingbot-map/example/courthouse --stride 3 --out data/courthouse
  .venv/bin/python run_mac.py --video wohnung.mov --out data/test --check --flat "Kanalblick Loft" --guests 5
"""

import argparse
import json
from pathlib import Path

from roomscan import frames, recon


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--video", type=Path)
    src.add_argument("--images", type=Path, help="folder of .jpg/.png frames")
    ap.add_argument("--stride", type=int, default=1, help="take every n-th image of --images")
    ap.add_argument("--limit", type=int, help="use at most this many frames")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--check", action="store_true", help="also run the Claude cleaning check")
    ap.add_argument("--flat", default="")
    ap.add_argument("--guests", type=int)
    args = ap.parse_args()

    if args.video:
        paths = frames.extract(args.video, args.out / "frames")
    else:
        paths = sorted(p for p in args.images.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
        paths = paths[:: args.stride]
    if args.limit:
        paths = paths[: args.limit]
    print(f"{len(paths)} Bilder, device {recon.device()}")
    stats = recon.reconstruct(paths, args.out)
    print(json.dumps(stats, indent=2))
    if args.check:
        from roomscan import check, server

        server._load_env()
        result = check.check(paths, args.flat, args.guests, "")
        (args.out / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"→ {args.out / 'scan.ply'}")


if __name__ == "__main__":
    main()
