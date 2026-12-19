"""Measure skin control directions, mask leakage and input preservation.

Pass the directory containing the public portrait.jpg listed in THIRD_PARTY.md.
This test runs the real detector, writes no photos and reports aggregate
pixel measurements. These checks cannot establish perceptual quality.
"""

import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np
import skin
from vision import Detector


PORTRAIT_SHA256 = "a6f11efaa834706db23f275b6115058fa87fc7f14362681e6abe14e82749de3e"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def fixture(folder):
    try:
        data = (folder / "portrait.jpg").read_bytes()
    except OSError:
        raise SystemExit("Cannot read portrait.jpg in the samples directory.") from None
    if hashlib.sha256(data).hexdigest() != PORTRAIT_SHA256:
        raise SystemExit("Use the exact portrait.jpg listed in THIRD_PARTY.md.")
    frame = cv.imdecode(np.frombuffer(data, np.uint8), cv.IMREAD_COLOR)
    check(frame is not None, "JPEG decoder unavailable")
    return cv.cvtColor(frame, cv.COLOR_BGR2RGB)


def measure(rgb, mask, unit):
    """Mean luma, absolute high-pass residual and narrow dark valley amplitude."""
    y = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY).astype(np.float32)
    base = cv.GaussianBlur(y, (0, 0), max(0.55, unit * 0.0023))
    width = 2 * max(1, round(unit * 0.011)) + 1
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (width, width))
    dark = cv.morphologyEx(base, cv.MORPH_BLACKHAT, kernel)
    return np.array([a[mask].mean() for a in (y, np.abs(y - base), dark)])


def run(rgb):
    detector = Detector()
    try:
        analysis = detector.analyze(rgb)
    finally:
        detector.close()
    faces, poses, parts = analysis.for_image(rgb)
    check(len(faces) == 1, "Expected one face in the reference portrait")
    ref = rgb.copy()
    seg = parts.copy()
    landmarks = faces[0].copy()
    region = skin._Region(rgb, landmarks)
    y, cr, cb = cv.split(cv.cvtColor(rgb, cv.COLOR_RGB2YCrCb).astype(np.float32))
    _, coverage, _, _ = skin._masks(region, y, cr, cb, parts)
    # Freeze all evaluation masks before the first adjustment.
    interior = (coverage > 0.78) & (parts == 3)
    eye = (
        np.maximum(*[region.poly(top + bottom[-2:0:-1], 0) for top, bottom, *_ in skin.EYES]) > 0.8
    )
    background = parts == 0
    check(
        interior.sum() > 20000 and eye.sum() > 300 and background.sum() > 350000,
        "Unexpectedly small evaluation regions",
    )
    print(
        f"Evaluation pixels: skin={interior.sum()} eyes={eye.sum()} background={background.sum()}"
    )

    def apply(**kwargs):
        result = skin.apply(rgb, faces, poses, dict(_parts=parts, **kwargs))
        check(result.dtype == rgb.dtype and result.shape == rgb.shape, "Invalid frame format")
        check(
            np.array_equal(ref, rgb)
            and np.array_equal(seg, parts)
            and np.array_equal(landmarks, faces[0]),
            "An input was mutated",
        )
        return result

    check(np.array_equal(apply(), ref), "Zero settings changed pixels")
    values = {}
    for key in ("baseline", "smooth", "wrinkle", "texture", "whiten", "matte", "combined"):
        params = {} if key == "baseline" else {key: 60}
        if key == "combined":
            params = dict(smooth=60, even_skin=60, wrinkle=60, blemish=60)
        result = apply(**params)
        diff = cv.absdiff(result, ref)
        eye_max = int(diff[eye].max())
        bg_max = int(diff[background].max())
        values[key] = measure(result, interior, region.unit)
        luma, residual, valley = values[key]
        print(
            f"{key:>9}  luma={luma:7.3f}  high-pass={residual:.3f}  "
            f"black-hat={valley:.3f}  max abs difference eyes={eye_max} background={bg_max}"
        )
        check(eye_max == bg_max == 0, f"{key} leaked into eye or background pixels")
    mean, high, dark = values["baseline"]
    check(values["smooth"][1] < 0.90 * high, "Smoothing failed to attenuate fine detail")
    check(values["texture"][1] > 1.10 * high, "Texture failed to increase fine detail")
    check(values["wrinkle"][2] < 0.90 * dark, "Dark fine lines were not attenuated")
    check(abs(values["wrinkle"][0] - mean) < 4, "Wrinkle control shifted overall brightness")
    check(values["whiten"][0] > mean + 4, "Whitening failed to brighten the skin")
    for key, cls in [("body_whiten", 2), ("hair_depth", 1), ("hair_tone", 1), ("hair_gloss", 1)]:
        diff = cv.absdiff(apply(**{key: 75}), ref)
        check(
            diff[parts == cls].any() and not diff[parts != cls].any(),
            f"Unexpected segmentation coverage for {key}",
        )
    params = dict.fromkeys(skin.FACE_KEYS, 72)
    check(
        np.array_equal(skin.apply(rgb, [], poses, params), ref),
        "Face adjustments changed pixels with no selected face",
    )
    print("Skin controls, region isolation and input preservation passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    cv.setNumThreads(3)
    run(fixture(parser.parse_args().samples))
