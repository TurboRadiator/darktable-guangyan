"""Offline local-brush, copy-safety and worker-result tests.

Pass the directory containing portrait.jpg and pose.jpg. All outputs live in
a temporary directory. The worker tests replace only the dialog's return value.
These tests do not drive a display, darktable itself, or a real user's library.
Run without -O in the plugin environment.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import errno
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np
from PIL import Image

import engine
import export_copy
import main as worker


def check_brushes(sample):
    rgb = cv.resize(sample, (401, 401))
    before = rgb.copy()
    original = cv.bitwise_not(rgb)
    backup = original.copy()
    assert np.array_equal(engine.brush(rgb, original, []), before)
    assert len(engine.TOOLS) == 11, "Update test cases for new tools"
    for tool in range(len(engine.TOOLS)):
        points = [[0.50, 0.50], [0.55, 0.50]]
        stroke = [tool, 70, 100, points]
        if tool == 9:
            stroke.append([200, 21, 100])
        result = engine.brush(rgb, original, [stroke])
        assert result.shape == rgb.shape and result.dtype == np.uint8
        assert np.array_equal(rgb, before) and np.array_equal(original, backup)
        assert np.array_equal(result, before) == (tool == 0), tool
        assert np.array_equal(result[:90], before[:90]), tool
        if tool == 9:
            assert np.array_equal(result[200, 200], [200, 21, 100])
        if tool == 10:
            assert np.array_equal(result[200, 200], original[200, 200])
        stroke[2] = 0
        assert np.array_equal(engine.brush(rgb, original, [stroke]), before), tool
        # Both endpoints of the normalized grid, as well as a single click.
        for point in ([0.0, 0.0], [1.0, 1.0]):
            tap = engine.brush(rgb, original, [[tool, 35, 80, [point]]])
            assert tap.shape == rgb.shape and tap.dtype == np.uint8
            assert np.array_equal(tap[90:-90, 90:-90], before[90:-90, 90:-90]), tool
    print("Brushes: pan, ten editing tools, zero strength, edge taps and ROI isolation passed.")


def check_directions():
    # A horizontal ramp exposes displacement direction. It also avoids
    # depending on image content for assertions about brightness.
    ramp = np.broadcast_to(np.arange(255, dtype=np.uint8)[None, :, None], (255, 255, 3)).copy()
    tap = [[0.5, 0.5]]

    def run(tool, points=tap):
        return engine.brush(ramp, ramp, [[tool, 120, 100, points]])

    assert run(4)[127, 127, 0] > 127
    assert run(5)[127, 127, 0] < 127
    assert run(6, [[0.5, 0.5], [0.55, 0.5]])[127, 127, 0] < 127
    assert run(7)[127, 138, 0] < 138
    assert run(8)[127, 138, 0] > 138
    path = [[9, 100, 100, tap, [255, 0, 0]], [10, 70, 100, tap]]
    assert np.array_equal(engine.brush(ramp, ramp, path)[127, 127], ramp[127, 127])
    print("Brushes: light, dark, push, expand, contract and stroke-order checks passed.")


def check_copies(folder, frame):
    source = folder / "test ' \u6d4b\u8bd5.png"
    Image.fromarray(frame).save(source)
    old = source.read_bytes()
    edited = cv.bitwise_not(frame)
    first = engine.save_copy(edited, source)
    assert first != source and first.suffix == ".png"
    with Image.open(first) as raw:
        assert raw.format == "PNG" and raw.info.get("icc_profile")
    assert np.array_equal(engine.read(first), edited)
    first_bytes = first.read_bytes()

    # Pre-occupy the next name with a symlink. Saving must not follow it.
    link = first.with_name(first.stem + "-2.png")
    link.symlink_to(source)
    with ThreadPoolExecutor(max_workers=3) as pool:
        copies = list(pool.map(lambda _: engine.save_copy(frame, source), range(3)))
    assert len(set(copies)) == 3 and not set(copies) & {first, source, link}
    for path in copies:
        assert np.array_equal(engine.read(path), frame)
    assert source.read_bytes() == old and first.read_bytes() == first_bytes
    assert link.is_symlink() and link.resolve() == source.resolve()

    with patch.object(export_copy.os, "link", side_effect=OSError(errno.EOPNOTSUPP, "no hardlinks")):
        fat_copy = engine.save_copy(frame, source)
        assert np.array_equal(engine.read(fat_copy), frame)
        assert source.read_bytes() == old
    # A failed encoder cannot leave a partial image in the album.
    existing = set(folder.iterdir())
    with patch.object(export_copy.Image.Image, "save", side_effect=OSError("test failure")):
        try:
            engine.save_copy(edited, source)
        except OSError:
            pass
        else:
            raise AssertionError("Encoder failure was not propagated")
    assert set(folder.iterdir()) == existing
    assert not list(folder.glob("*.part"))
    long_path = folder / ("\u56fe" * 80 + ".png")
    long_path.write_bytes(old)
    assert np.array_equal(engine.read(engine.save_copy(edited, long_path)), edited)
    assert long_path.read_bytes() == old
    print(
        "Copies: RGB/profile round trip, concurrent saves, symlink, long names and failure cleanup passed."
    )


def check_worker(folder, sample):
    job = folder / "job"
    job.mkdir()
    source = folder / "source.png"
    Image.fromarray(sample).save(source)
    old = source.read_bytes()
    (job / "input.png").write_bytes(old)
    before = set(folder.rglob("*"))

    def edit(response):
        # No GUI is shown. Detection, worker control flow, rendering and
        # file I/O use the same code as a normal invocation.
        dialog = SimpleNamespace(edit=lambda *args: response)
        with patch.dict(sys.modules, studio=dialog):
            worker.main(job, source, "edit", 2)

    edit(None)
    assert set(folder.rglob("*")) == before, "Cancel wrote files"
    assert source.read_bytes() == old
    edit({})
    assert (job / "skip").is_file() and not (job / "result").exists()
    assert set(folder.iterdir()) == {job, source}
    (job / "skip").unlink()
    stroke = [9, 100, 100, [[0.5, 0.5]], [17, 200, 129]]
    edit({"brightness": 20, "strokes": [stroke]})
    params = json.loads((job / "params.json").read_text())
    assert params == {"brightness": 20}, "Local strokes were forwarded to batch mode"
    first = Path((job / "result").read_text())
    first_rgb = engine.read(first)
    h, w = sample.shape[:2]
    assert np.array_equal(first_rgb[h // 2, w // 2], [17, 200, 129])
    (job / "result").unlink()
    worker.main(job, source, "reuse", 1)
    second = Path((job / "result").read_text())
    assert first != second and first.exists()
    assert np.array_equal(engine.read(second), engine.filters.apply(sample, params))
    assert source.read_bytes() == old and (job / "input.png").read_bytes() == old
    print(
        "Worker: dialog-result simulation for cancellation, unchanged skip, edit and brush-free reuse passed."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    folder = parser.parse_args().samples
    frame = engine.read(folder / "portrait.jpg")
    check_brushes(frame)
    check_directions()
    with tempfile.TemporaryDirectory() as temp:
        check_copies(Path(temp), cv.resize(frame, (130, 170)))
    with tempfile.TemporaryDirectory() as temp:
        check_worker(Path(temp), engine.read(folder / "pose.jpg"))


if __name__ == "__main__":
    main()
