"""Numerical regression with synthetic pairs. Does not read test photographs."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from fit import evaluate, fit
from measure import align

import lut3d
import numpy as np


def main():
    rng = np.random.default_rng(202612)
    training = []
    for _ in range(5):
        x = rng.uniform(.03, .97, size=(1200, 3))
        y = x + .21 * x * (1-x)
        training.append((x, y))
    table, info = fit(training)
    assert table.dtype == np.dtype('<u2') and table.shape == (33, 33, 33, 3)
    assert np.isfinite(info['cv_mean'])
    assert not table[0, 0, 0].any()
    assert np.all(table[-1, -1, -1] == 65535)
    for c in range(3):
        assert np.diff(table[..., c].astype(int), axis=c).min() >= 0
    ramp = np.repeat(np.arange(65536, dtype=np.uint16)[:, None], 3, axis=1)
    result = lut3d.apply(ramp[None], table.astype('f') / 65535)[0].astype(int)
    assert np.ptp(result, axis=1).max() <= 1
    assert np.diff(result, axis=0).min() >= 0
    x = rng.uniform(.03, .97, size=(4096, 3))
    scores = evaluate(table, x, x + .21 * x * (1-x))
    assert scores['after'] < scores['before'] * .25
    blank = np.zeros((256, 384, 3), dtype='f')
    try:
        align(blank, blank)
    except ValueError:
        pass
    else:
        raise AssertionError("Blank frames must not pass registration")
    print('Synthetic holdout, grid, grayscale, channel ramps and registration checks passed.')


if __name__ == '__main__':
    main()
