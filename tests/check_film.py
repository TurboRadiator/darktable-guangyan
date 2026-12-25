"""Public sample and numeric checks for the camera and film 3D LUT library."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]
import numpy as np
from PIL import Image

import profiles


def _trilinear(image, table):
    """Independent double-precision interpolation for an sRGB16 frame."""
    xyz = image.astype(np.float64) * ((len(table) - 1) / 65535)
    lo = np.minimum(xyz.astype(np.int32), len(table) - 2)
    fraction = xyz - lo
    total = np.zeros_like(xyz)
    for vertex in np.ndindex(2, 2, 2):
        rgb = tuple(np.moveaxis(lo + vertex, -1, 0))
        weights = np.where(vertex, fraction, 1 - fraction)
        total += table[rgb] * weights.prod(axis=-1, keepdims=True)
    return np.rint(total * 65535)


def check(samples):
    entries = [k for group in profiles.collections().values() for k in group]
    assert len(set(entries)) == len(entries)
    assert set(profiles.NEW_KEYS).issubset(entries) and len(profiles.NEW_KEYS) >= 38
    assert all(profiles.description(key) for key in entries)
    assert {
        "h3d_ccd",
        "h4d_ccd",
        "h5d_ccd",
        "x1d",
        "x2d",
        "gr_positive",
        "gr_negative",
        "fuji_classic_chrome",
        "kodak_portra_400",
        "fuji_superia_400",
        "ilford_hp5",
        "vision3_500t",
    }.issubset(entries)
    with Image.open(samples / "portrait.jpg") as image:
        portrait = np.asarray(image.convert("RGB").resize((96, 120)))

    rng = np.random.default_rng(42)
    rgb = rng.integers(0, 65536, (96, 128, 3), dtype="u2")
    axis = np.arange(65536, dtype="u2").reshape(256, 256, 1)
    gray = np.repeat(axis, 3, axis=-1)
    # A range of warm patches chosen to catch excess teal or magenta casts.
    patches = (
        np.array(
            [
                [
                    [84, 53, 42],
                    [120, 81, 62],
                    [169, 103, 78],
                    [186, 135, 105],
                    [208, 151, 121],
                    [216, 181, 160],
                    [236, 200, 189],
                    [243, 227, 211],
                ]
            ],
            dtype="u2",
        )
        * 257
    )
    previews = []
    min_levels = 65536
    max_error = 0
    mean_error = []
    mono = 0
    for key in profiles.NEW_KEYS:
        options = {"profile": key}
        recipe = profiles._RECIPES[key]
        table = profiles.table(options)
        assert table.shape == (33, 33, 33, 3) and table.dtype == np.float32
        assert np.isfinite(table).all() and 0 < table.min() < table.max() < 1, key
        out = profiles.apply(rgb, options)
        assert out.dtype == rgb.dtype and out.shape == rgb.shape
        assert np.array_equal(profiles.apply(rgb, dict(options, lut_strength=0)), rgb)
        assert np.max(np.abs(_trilinear(rgb, table) - out)) <= 1, key
        # Independently detect excessive discretization error in the 33^3
        # lattice, distinct from implementation error in the interpolator.
        direct = profiles._bake(rgb.astype("f") / 65535, recipe)
        err = np.abs(out.astype("f") / 65535 - direct)
        max_error = max(max_error, float(err.max()))
        mean_error.append(float(err.mean()))
        assert err.mean() < 0.00055 and err.max() < 0.01, key
        graded = profiles.apply(gray, options).reshape(-1, 3)
        assert np.all(graded[1:] >= graded[:-1]), key
        min_levels = min(min_levels, np.unique(graded[:, 1]).size)
        if isinstance(recipe, profiles._Mono):
            assert not np.any(np.ptp(out, axis=2)), key
            mono += 1
        else:
            warm = profiles.apply(patches, options)[0]
            assert np.all(warm[:, :-1] > warm[:, 1:]), key
        previews.append(profiles.apply(portrait, options).reshape(-1))
    assert min_levels > 48000 and mono >= 6
    # Compare every pair on a real photograph. This catches accidental
    # duplicates and profiles that differ only by a rounding code or two.
    rows = np.array(previews, dtype=np.float64)
    gram = rows @ rows.T / rows.shape[1]
    diag = np.diag(gram)
    mse = diag[:, None] + diag[None, :] - 2 * gram
    np.fill_diagonal(mse, np.inf)
    assert mse.min() > 1
    print(
        f"{len(rows)} distinct LUTs including {mono} monochrome. "
        f"Minimum pairwise portrait RMS {np.sqrt(mse.min()):.2f}/255. "
        f"Monotone neutral ramps with at least {min_levels} green codes."
    )
    print(
        f"{len(rows) * rgb.size} channels vs double trilinear within 1/65535. "
        f"Direct grade vs 33-cube sampling mean {np.mean(mean_error):.6f}, "
        f"max {max_error:.6f} (unit scale)."
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]))
