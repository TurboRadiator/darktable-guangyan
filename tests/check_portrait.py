"""Stress detection, lighting and colour placement on a public reference face.

The variants are controlled transforms of ONE portrait. They are useful for
regression but cannot estimate detection rates or visual appeal in the wild.
Pass the sample directory named in TESTING.md. Writes no photos or masks.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT))

import cv2 as cv
import numpy as np
from check_skin import fixture
import skin
from vision import Detector


def variants(rgb):
    # Approximate nose positions measured on the public portrait. Check these
    # as well as the counts, so a spurious face cannot replace a missing one.
    yield "full", rgb, [(407, 232)]
    for gain in (0.2, 0.07, 0.035, 0.02):
        yield f"dark-{gain}", np.rint(rgb * gain).astype(np.uint8), [(407, 232)]
    for n in (900, 500, 370, 280, 210, 165):
        small = cv.resize(rgb, (round(n * 0.8), n), interpolation=cv.INTER_AREA)
        img = np.full((1250, 1550, 3), 75, np.uint8)
        x = 1145 - small.shape[1] // 2
        img[140 : 140 + n, x : x + small.shape[1]] = small
        nose = (1145, 140 + 0.226 * n)
        yield f"distant-{n}", img, [nose]
        group = img.copy()
        group[115:1040, 24:764] = cv.resize(rgb, (740, 925), interpolation=cv.INTER_AREA)
        yield f"pair-{n}", group, [(392, 324), nose]
    for n in (300, 200, 125, 95, 67):
        img = np.full((1100, 1600, 3), 101, np.uint8)
        x = 1175 - n // 2
        img[330 : 330 + n, x : x + n] = cv.resize(
            rgb[30:430, 205:605], (n, n), interpolation=cv.INTER_AREA
        )
        nose = (1175, 330 + n * 0.505)
        yield f"head-{n}", img, [nose]
        yield f"dim-head-{n}", np.rint(img * 0.09).astype(np.uint8), [nose]
    for deg in (35, 60, -45, 77):
        mat = cv.getRotationMatrix2D((410, 220), deg, 0.83)
        yield f"roll-{deg}", cv.warpAffine(rgb, mat, rgb.shape[1::-1]), [mat @ [407, 232, 1]]


def detection(detector, rgb):
    tested = expected = found = 0
    full = None
    for name, img, noses in variants(rgb):
        source = img.copy()
        a = detector.analyze(img)
        assert np.array_equal(img, source), name
        fs, _, parts = a.for_image(img)
        assert len(fs) <= len(noses), name
        hits = 0
        for f in fs:
            gap = np.min(np.linalg.norm(noses - f[1], axis=1))
            span = np.linalg.norm(f[10] - f[152])
            assert gap < max(7, 0.12 * span), name
            hits += 1
        if name == "full":
            full = a
            assert hits == 1
        if name == "pair-280":
            assert hits == 2 and fs[0][1, 0] < fs[1][1, 0]
            fs, ps, labels = a.for_image(img, 2)
            result = skin.apply(img, fs, ps, dict(face_light=47, blush=50, _parts=labels))
            assert np.array_equal(img[:, :780], result[:, :780])
            assert np.any(img[:, 780:] != result[:, 780:]) and np.any(parts[:, 780:] == 3)
        if name == "dim-head-125":
            assert hits == 1
        tested += 1
        found += hits
        expected += len(noses)
    # Allow minor floating-point and inference-runtime differences.
    print(f"One public portrait, {tested} variants: {found}/{expected} located faces")
    assert found >= expected - 2
    for noise in (0, 15, 42):
        blank = np.random.default_rng(42).normal(110, noise, (780, 1140, 3))
        assert not detector.analyze(np.clip(blank, 0, 255).astype(np.uint8)).faces
    return full


def controls(rgb, analysis):
    fs, ps, parts = analysis.for_image(rgb)
    face = fs[0]
    region = skin._Region(rgb, face)
    core = region.poly(skin.OVAL, 0.022) > 0.95
    eyes = (
        np.maximum(*[region.poly(top + bottom[-2:0:-1], 0) for top, bottom, *_ in skin.EYES]) > 0.8
    )
    lips = region.poly(skin.LIPS, 0) > 0.8
    mouth = region.poly(skin.MOUTH, 0) > 0.8
    nose = region.path(face[[168, 6, 197, 4, 2]], 0, 0.19) > 0.8
    patch = region.spot(205, 0.074, 0.071) > 0.3
    damaged = parts.copy()
    damaged[patch] = 0

    def apply(frame=rgb, seg=parts, **p):
        out = skin.apply(frame, fs, ps, dict(_parts=seg, **p))
        assert out.dtype == frame.dtype and out.shape == frame.shape
        return out

    light = apply(face_light=70)
    coverage = (cv.absdiff(light, rgb).max(axis=2)[core] >= 2).mean()
    repaired = apply(seg=damaged, face_light=70)
    patch_coverage = (cv.absdiff(repaired, rgb).max(axis=2)[patch] >= 2).mean()
    print(f"Fill +70: {coverage:.2%} face interior, {patch_coverage:.2%} missing cheek label")
    assert min(coverage, patch_coverage) > 0.98
    assert np.array_equal(light[parts == 0], rgb[parts == 0])
    assert np.all(light >= rgb) and np.all(apply(face_light=-70) <= rgb)
    assert np.all(cv.absdiff(light, repaired)[patch] <= 3)
    blush = apply(blush=100)
    diff = cv.absdiff(blush, rgb)
    assert not diff[eyes | lips | nose | (parts == 0)].any()

    def gray(frame):
        return cv.cvtColor(frame, cv.COLOR_RGB2GRAY)

    shift = cv.absdiff(gray(blush), gray(rgb)).max()
    print(f"Blush +100: peak channel shift {diff.max()}/255, peak luma shift {shift}/255")
    assert 8 <= diff.max() <= 20 and shift <= 4

    def pigment_at(index):
        x, y = np.rint(face[index]).astype(int)
        return diff[y - 4 : y + 4, x - 4 : x + 4, 0].mean()

    for apple, temple in [(205, 116), (425, 345)]:
        assert pigment_at(apple) > pigment_at(temple)
    assert not cv.absdiff(apply(shadow=100), rgb)[eyes].any()
    assert not cv.absdiff(apply(lip=100, gloss=70), rgb)[mouth].any()
    source = rgb.astype(np.uint16) * 257
    result = apply(frame=source, face_light=37, blush=63, lip=70, shadow=47)
    assert np.any(result[core] % 257)
    assert np.array_equal(source[parts == 0], result[parts == 0])
    print("Eye, lip, nose, background and 16-bit checks passed")


def main():
    cv.setNumThreads(3)
    rgb = fixture(Path(sys.argv[1]))
    detector = Detector()
    try:
        analysis = detection(detector, rgb)
    finally:
        detector.close()
    controls(rgb, analysis)


if __name__ == "__main__":
    main()
