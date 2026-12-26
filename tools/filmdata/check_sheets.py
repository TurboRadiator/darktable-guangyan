"""Cross-check digitized density curves against two pinned manufacturer PDFs.

Only numerical residuals are printed. No PDFs or PDF graphics are distributed.
Run separately from the table generator. See README.md for the two documents.
"""

import argparse
import hashlib
from pathlib import Path

import numpy as np
import pdfplumber
import spectral_film_lut as sfl

# Last page. Left chart frame in PDF points, top-left origin, x=-4..1 log H.
# IDs follow the file's order of vector paths (R, G, B in each tuple).
SHEETS = {
    "portra.pdf": (
        "70b15171673c5d01505f58ace448995ad72acbe5e401d1966563a61ac0712838",
        sfl.KODAK_PORTRA_400,
        (81.163, 102.853, 184.449, 184.515), 4.0, (26, 25, 24),
    ),
    "pro400h.pdf": (
        "9a2ca2d506cf57c7747ae5b9557d34a6102a76c009b2bb4eaedde829615205d6",
        sfl.FUJI_PRO_400H,
        (78.629, 105.038, 206.894, 144.533), 3.5, (55, 54, 53),
    ),
}


def path_points(segments):
    points = []
    for op, *xy in segments:
        if (op == "m" and not points) or op == "l":
            points.append(xy[-1])
        elif op == "c":
            a, b, c, d = np.asarray([points[-1], *xy])
            t = np.linspace(0, 1, 257)[1:, None]
            u = 1 - t
            points.extend(u**3 * a + 3 * u**2 * t * b + 3 * u * t**2 * c + t**3 * d)
        else:
            raise ValueError(f"Unexpected drawing instruction {op}.")
    x, y = np.asarray(points).T
    if np.any(np.diff(x) <= 0):
        raise ValueError("Density path must move strictly to the right.")
    return x, y


def check(directory):
    if sfl.__version__ != "0.20.1":
        raise RuntimeError("Run with spectral-film-lut 0.20.1.")
    for filename, (digest, stock, frame, density, ids) in SHEETS.items():
        path = directory / filename
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"The PDF revision or chart layout of {filename} has changed.")
        left, top, width, height = frame
        compared, total = [], 0
        with pdfplumber.open(path) as pdf:
            paths = pdf.pages[-1].curves
            for channel, index in enumerate(ids):
                x, y = path_points(paths[index]["path"])
                logh = -4 + 5 * (x - left) / width
                dens = density * (1 - (y - top) / height)
                points = stock.sensiometric_curve[channel]
                sx, sy = np.asarray(list(points.items())).T
                valid = (logh[0] <= sx) & (sx <= logh[-1])
                total += len(sx)
                if valid.sum() < len(sx) - 2:
                    raise ValueError("Too few overlapping points.")
                compared.extend(np.abs(np.interp(sx[valid], logh, dens) - sy[valid]))
        print(f"{stock.name}  n={len(compared)}/{total}  "
              f"mean |ΔD|={np.mean(compared):.6f}  max |ΔD|={max(compared):.6f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Contains portra.pdf and pro400h.pdf")
    check(parser.parse_args().directory)
