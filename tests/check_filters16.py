"""Offline checks for native 16-bit filter precision and memory use.

No images are written or read. The optional --full run uses a synthetic
7360x4912, three-channel frame. Run with the plugin's own OpenCV 4.13.
"""

import argparse
from pathlib import Path
import resource
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]
import cv2 as cv
import numpy as np
import filters


def run(rgb, settings):
    result = filters.apply(rgb, settings)
    assert result.dtype == rgb.dtype and result.shape == rgb.shape
    return result


def test_gradient():
    ramp = np.arange(65536, dtype=np.uint16).reshape(256, 256)
    rgb = np.repeat(ramp[:, :, None], 3, axis=2)
    assert np.array_equal(run(rgb, {}), rgb)
    assert np.array_equal(run(rgb, dict(look=3, strength=0)), rgb)
    assert np.array_equal(run(rgb, dict(negative=100)), 65535 - rgb)
    # This transfer function has an analytic solution at every input code.
    gain = 2 ** (-0.37 * 1.65 / 2.2)
    reference = np.rint(ramp.astype(np.float64) * gain).astype(np.uint16)
    assert np.array_equal(run(rgb, dict(exposure=-37))[:, :, 0], reference)
    for p in (
        dict(temperature=15),
        dict(curve_all_mid=18),
        dict(vibrance=18),
        dict(sharpen=12),
        dict(flash=30, _parts=np.ones(ramp.shape, np.uint8)),
    ):
        assert len(np.unique(run(rgb, p)[:, :, 0])) > 40000, list(p)
    levels = []
    for look in range(1, len(filters.LOOKS)):
        out = run(rgb, dict(look=look, strength=100))
        levels.append(len(np.unique(out[:, :, 1])))
    assert min(levels) > 40000
    print(
        f"Ramp: exact 65536-code inversion and exposure. {len(levels)} looks, "
        f"at least {min(levels)} distinct green codes each."
    )


def test_precision():
    rng = np.random.default_rng(8149)
    # Two frames round to the exact same 8-bit image. Processing must still
    # distinguish them even if a final image happens to occupy many levels.
    base = rng.integers(40, 211, size=(128, 157, 3), dtype=np.uint16) * 257
    variant = base + 31
    assert np.array_equal(np.rint(base / 257), np.rint(variant / 257))
    matte = np.zeros(base.shape[:2], np.uint8)
    matte[30:102, 22:109] = 3
    source = base.copy()
    mask = matte.copy()
    scenarios = [
        dict(exposure=20, brilliance=13, highlights=-11, auto_light=18),
        dict(temperature=-15, split_light=25, tint=8, curve_g_high=6),
        dict(saturation=29, vibrance=30, hsl_l_green=15),
        dict(luma_noise=38, chroma_noise=44, global_texture=31, structure=9),
        dict(subject_light=21, bg_dim=8, bg_blur=30, _parts=matte),
        dict(subject_light=21, bg_dim=8, bg_blur=92, _parts=matte),
        dict(zoom_blur=30, paint=24, gauss=15, sketch=5),
        dict(grain=17, bloom=28, diffusion=21, vignette=13, halation=19),
        dict(look=5, strength=100),
    ]
    for p in scenarios:
        a, b = run(base, p), run(variant, p)
        assert np.mean(a != b) > 0.85, list(p)
    print(f"Precision: {len(scenarios)} scenarios distinguish equal 8-bit previews.")

    total = 0
    for group in filters.GROUPS.values():
        for key, _, low, high, default in group:
            for endpoint in (low, high):
                if endpoint == default:
                    continue
                a = run(base, {key: endpoint, "_parts": matte})
                assert not np.array_equal(a, base), (key, endpoint)
                total += 1
    assert np.array_equal(matte, mask) and np.array_equal(base, source)
    for shape in ((1, 1), (12, 21), (350, 370)):
        all_params = dict.fromkeys(filters._LIMITS, 65)
        all_params.update(look=3, _parts=np.ones(shape, np.uint8))
        for white, dtype in ((255, np.uint8), (65535, np.uint16)):
            image = rng.integers(0, white + 1, size=(*shape, 3), dtype=dtype)
            assert np.array_equal(run(image, all_params), run(image, all_params))
    print(f"Controls: {total} 16-bit endpoints changed pixels. Tiny images and determinism passed.")


def full_frame():
    shape = 4912, 7360
    rgb = np.empty((*shape, 3), np.uint16)
    rgb[:] = np.linspace(3200, 62000, shape[1], dtype=np.uint16)[None, :, None]
    mask = np.zeros(shape, np.uint8)
    mask[800:4000, 1200:6000] = 3
    settings = dict.fromkeys(filters._LIMITS, 17)
    settings.update(_parts=mask, look=2, strength=46)
    started = time.monotonic()
    result = run(rgb, settings)
    assert np.any(result[::101, ::101] != rgb[::101, ::101])
    peak_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(
        f"7360x4912, all controls: {time.monotonic() - started:.1f} s, "
        f"peak process RSS {peak_mib:.1f} MiB. No disk output."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    cv.setNumThreads(3)
    test_gradient()
    test_precision()
    if args.full:
        full_frame()
