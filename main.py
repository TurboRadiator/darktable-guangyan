"""Entry point executed by darktable inside the same Flatpak."""

import os, sys, json, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]


def main(job, source, mode, count):
    from vision import Detector, scaled
    from engine import read, render, save_copy, write_json, NATURAL
    import numpy as np

    rgb = read(job / "input.png")
    d = Detector()
    try:
        a = d.analyze(rgb)
    finally:
        d.close()
    if mode == "edit":
        from studio import edit

        prefs = (
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "darktable"
            / "guangyan.json"
        )
        p = edit(scaled(rgb, 1550), a, count, prefs)
        if p is None:
            return
    elif mode == "quick":
        p = dict(NATURAL)
    elif mode == "reuse":
        p = json.loads((job / "params.json").read_text())
    else:
        raise ValueError(mode)
    if mode != "reuse":
        # Coordinates of local brush corrections apply only to the reference frame.
        write_json(job / "params.json", {k: v for k, v in p.items() if k != "strokes"})
    result = render(rgb, a, p)
    if np.array_equal(result, rgb):
        (job / "skip").write_text("unchanged")
        return
    dest = save_copy(result, source)
    (job / "result").write_text(str(dest))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    try:
        main(folder, Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    except Exception as e:
        traceback.print_exc()
        (folder / "error").write_text(type(e).__name__ + " " + str(e)[:165])
        sys.exit(1)
