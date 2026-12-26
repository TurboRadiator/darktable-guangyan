"""Compare the plugin's packed 16-bit tables with the spectral model on public RGB fixtures."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

from build import STOCKS, evaluate, render, stats


TABLES = Path(__file__).resolve().parents[2] / "color_data"
SAMPLES = {
    "portrait.jpg": "a6f11efaa834706db23f275b6115058fa87fc7f14362681e6abe14e82749de3e",
    "pose.jpg": "c8a830ed683c0276d713dd5aeda28f415f10cd6291972084a40d0d8b934ed62b",
}


def check(directory):
    for name, digest in SAMPLES.items():
        path = directory / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} must match the public fixture listed in THIRD_PARTY.md")
        with Image.open(path) as image:
            pixels = np.asarray(image.convert("RGB"))[::8, ::8].astype(np.uint16) * 257
        differences = []
        for paper, keys in STOCKS.items():
            for key in keys:
                raw = TABLES / ("film_" + key.lower() + ".rgb16")
                grid = np.fromfile(raw, dtype="<u2").reshape(33, 33, 33, 3)
                expected = render(pixels / 65535, key, paper)
                _, delta_e, _ = evaluate(grid, pixels, expected)
                differences.append(delta_e)
        all_de = np.stack(differences)
        if not np.isfinite(all_de).all() or all_de.mean() > 0.1:
            raise ValueError(f"{name} failed the packed-table regression check.")
        print(name, all_de.size, stats(all_de))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path, help="Contains the two public JPEG fixtures")
    check(parser.parse_args().samples)
