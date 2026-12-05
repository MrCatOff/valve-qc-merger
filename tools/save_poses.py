"""Save poses for Player previews into storage/poses (shipped with the program).

Each sequence of a model (a CSO shop model's ``shop_*_Upper``, by default) is
read at frame 0 and saved as the bones' aims — no mesh, no textures:
``<sex>_<sequence>.json`` (``female_shop_default.json``, …).

    python tools/save_poses.py tmp/19s1pirategirl-shop.mdl --sex female
    python tools/save_poses.py tmp/707-shop.mdl --sex male
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from valve_qc_merger.preview.players import (  # noqa: E402
    POSES_DIR,
    load_pose,
    pose_folder,
    pose_sequences,
    save_pose,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", type=Path, help="a .mdl or a decompiled model folder")
    parser.add_argument("--sex", choices=("female", "male"), required=True)
    parser.add_argument("--match", default=r"(?i)^shop_.*_upper$",
                        help="sequences to save (regex; default: shop_*_Upper)")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / POSES_DIR)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as cache:
        folder = pose_folder(args.model, Path(cache))
        wanted = [s for s in pose_sequences(folder) if re.search(args.match, s)]
        for sequence in wanted:
            slug = re.sub(r"[^a-z0-9]+", "_", re.sub(r"(?i)_upper$", "", sequence).lower())
            path = args.out / f"{args.sex}_{slug.strip('_')}.json"
            save_pose(load_pose(folder, sequence), path, sex=args.sex,
                      source=args.model.name, sequence=sequence)
            print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
