"""Generate the v0.4 public .cube collection and offline color lab."""

import argparse
import base64
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform not in ("darwin", "win32"):
    sys.path.insert(1, str(ROOT / "lib"))

import numpy as np
import profiles
import lut3d


def build(dest):
    dest.mkdir(parents=True, exist_ok=False)
    rows = []
    for group, entries in profiles.collections().items():
        for key, name in entries.items():
            if key not in profiles.NEW_KEYS:
                continue
            recipe = profiles._RECIPES[key]
            grid = profiles.builtin(key).astype("<f4")
            path = dest / (key + ".cube")
            profiles.export(path, dict(profile=key))
            if not np.array_equal(grid, lut3d.load_cube(path)):
                raise ValueError(f"{key} round-trip mismatch")
            rows.append(
                dict(
                    key=key,
                    name=name,
                    group=group.removeprefix("创意 · "),
                    caption=recipe.caption,
                    meta=recipe._asdict(),
                    table=base64.b64encode(grid.tobytes()).decode("ascii"),
                )
            )
    template = Path(__file__).with_name("lab.template.html").read_text(encoding="utf-8")
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (dest / "index.html").write_text(template.replace("@@LOOKS@@", payload), encoding="utf-8")
    print(f"Verified {len(rows)} LUTs and wrote index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="A new, empty output folder")
    build(parser.parse_args().destination)
