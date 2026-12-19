"""End-to-end numerical checks. Takes a directory with portrait.jpg and pose.jpg.

Does not write photos. This validates control plumbing, never visual quality.
Run under the same Python environment as the plugin, without -O.
"""

import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np

import filters
import geometry
import skin
from vision import Detector

MODULES = (skin, geometry, filters)


def controls(module):
    return [row for group in module.GROUPS.values() for row in group]


def read(path):
    frame = cv.imread(str(path))
    if frame is None:
        raise ValueError(f"Cannot open sample: {path.name}")
    return cv.cvtColor(frame, cv.COLOR_BGR2RGB)


def run(module, sample, p):
    rgb, faces, poses, mask = sample
    before, mask_before = rgb.copy(), mask.copy()
    params = dict(p, _parts=mask)
    result = (
        module.apply(rgb, params) if module is filters else module.apply(rgb, faces, poses, params)
    )
    assert np.array_equal(before, rgb) and np.array_equal(mask_before, mask), (module, p)
    assert result.dtype == np.uint8 and result.shape == rgb.shape, (module, p)
    return result


def check_controls(portrait, body):
    keys = [k for m in MODULES for k, *_ in controls(m)]
    assert len(keys) == len(set(keys)), "Control key collision"
    inactive = []
    for m in MODULES:
        rows = controls(m)
        zero = {k: 0 for k, *_ in rows}
        for sample in portrait, body:
            assert np.array_equal(run(m, sample, zero), sample[0]), m
            for index in (2, 3):
                run(m, sample, {r[0]: r[index] for r in rows})
        count = 0
        for key in zero:
            sample = body if key in geometry.BODY_KEYS else portrait
            result = run(m, sample, {key: 75})
            if np.array_equal(result, sample[0]):
                inactive.append(key)
            else:
                count += 1
        print(f"{m.__name__}: {count}/{len(rows)} single adjustments changed pixels at +75")
    print(f"Controls: {len(keys)}. No visible numerical change: {inactive}")
    return inactive


def check_looks(portrait):
    seen = set()
    for i, label in enumerate(filters.LOOKS[1:], 1):
        output = run(filters, portrait, dict(look=i, strength=100))
        source = run(filters, portrait, dict(look=i, strength=0))
        assert np.array_equal(source, portrait[0]), label
        assert not np.array_equal(source, output), label
        seen.add(hashlib.sha256(output).digest())
    assert len(seen) == len(filters.LOOKS) - 1
    print(f"Looks: {len(seen)} distinct full-strength outputs, exact zero-strength identity")


def check_directions(portrait):
    rgb, faces, poses, mask = portrait
    assert run(skin, portrait, {"whiten": 65}).mean() > rgb.mean()
    assert run(filters, portrait, {"exposure": -35}).mean() < rgb.mean()
    gray = run(filters, portrait, {"saturation": -100})
    assert np.max(np.ptp(gray, axis=2)) <= 1
    # A horizontal ramp reveals where each pixel was sampled from. A thinner
    # face samples from farther left on the left and farther right on the right.
    h, w = mask.shape
    ramp = np.broadcast_to(np.linspace(0, 255, w, dtype="uint8")[None, :, None], (h, w, 3)).copy()
    test = ramp, faces, poses, mask
    warped = run(geometry, test, {"slim": 95})
    for sign, index in ((-1, 132), (1, 361)):
        x, y = np.rint(faces[0][index]).astype(int)
        patch = np.s_[y - 2 : y + 3, x - 2 : x + 3]
        assert sign * (warped[patch].mean() - ramp[patch].mean()) > 0
    assert np.array_equal(warped[:10], ramp[:10])
    print("Direction: skin brightening, exposure, desaturation, both cheeks inward passed")


def check_targets(detector, portrait):
    # A two-panel montage lets us assert that picking one face does not edit
    # pixels on the other side. The two detections are independent.
    rgb = portrait[0]
    panel = np.concatenate((rgb, rgb[:, ::-1]), axis=1)
    analysis = detector.analyze(panel)
    assert len(analysis.faces) == 2, f"Montage: {len(analysis.faces)} faces"
    for target in (1, 2):
        sample = panel, *analysis.for_image(panel, target)
        assert len(sample[1]) == 1
        for m, p in ((geometry, {"auto_face": 65}), (skin, {"whiten": 65})):
            changed = cv.absdiff(run(m, sample, p), panel)
            counts = [np.count_nonzero(side) for side in np.hsplit(changed, 2)]
            assert counts[target - 1] > 0 and counts[2 - target] == 0, (m, target, counts)
    missed = panel, *analysis.for_image(panel, 3)
    assert not missed[1] and not missed[2]
    print("Montage: left/right isolation and missing target passed")


def check_no_person(detector):
    gray = np.full((420, 400, 3), 115, np.uint8)
    faces, poses, mask = detector.analyze(gray).for_image(gray)
    sample = gray, faces, poses, mask
    assert not faces and not poses and not np.any(mask), "Detection on blank frame"
    for m, keys in (
        (skin, skin.FACE_KEYS + skin.PART_KEYS),
        (geometry, geometry.FACE_KEYS | geometry.BODY_KEYS),
        (filters, filters.PART_KEYS),
    ):
        assert np.array_equal(run(m, sample, dict.fromkeys(keys, 80)), gray), m
    print("Empty frame: no detections, portrait-only controls preserved pixels")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    folder = parser.parse_args().samples
    cv.setNumThreads(3)
    detector = Detector()
    try:

        def detect(name):
            rgb = read(folder / name)
            return rgb, *detector.analyze(rgb).for_image(rgb)

        portrait, body = detect("portrait.jpg"), detect("pose.jpg")
        assert portrait[1] and body[2], "Fixture requires a face and a full pose"
        inactive = check_controls(portrait, body)
        check_looks(portrait)
        check_directions(portrait)
        check_targets(detector, portrait)
        check_no_person(detector)
        if inactive:
            raise SystemExit(
                f"No change: {inactive}. Check fixture content and parameter dependencies."
            )
    finally:
        detector.close()


if __name__ == "__main__":
    main()
