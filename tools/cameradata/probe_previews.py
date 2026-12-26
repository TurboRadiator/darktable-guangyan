"""Diagnostic only. Compare darktable RGB to reduced IFD0 previews, never fit them."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from fit import loss
from measure import measure

import cv2 as cv
import numpy as np


def probe(root):
    cv.setNumThreads(3)
    cases = (
        (2851, 2851, '3FR'), (2631, 2631, '3FR'),
        (931, 931, 'fff'), (1640, 1640, 'fff'),
        (6565, 6565, '3FR'), (6567, 6567, '3FR'),
        (6565, 6566, 'fff'), (6567, 6568, 'fff'),
    )
    for source, target, ext in cases:
        png = root / f'r{source}.png'
        raw = root / f'r{target}.{ext}'
        if not (png.is_file() and raw.is_file()):
            continue
        a = cv.imdecode(np.fromfile(png, np.uint8), cv.IMREAD_UNCHANGED)
        b = cv.imdecode(np.fromfile(raw, np.uint8), cv.IMREAD_ANYCOLOR | cv.IMREAD_IGNORE_ORIENTATION)
        if a is None or a.dtype != np.uint16 or b is None or b.dtype != np.uint8:
            raise ValueError(f'Cannot decode 16-bit render and embedded preview for {target}')
        x, y, info = measure(a[:, :, ::-1].astype('f')/65535, b[:, :, ::-1].astype('f')/255)
        print(source, target, info['count'], round(float(loss(x, y).mean()), 3))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    probe(parser.parse_args().source)
