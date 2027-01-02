"""Numerical 16-bit regression for skin and geometry, using public JPEG fixtures.

The fixtures supply detections and approximate colour only. Additional 16-bit
signals, invisible to an 8-bit round trip, test actual native-depth behaviour.
Run with the samples directory. No output image is written.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np
import geometry
import skin
from vision import Detector


def fixture(detector, path):
    rgb = cv.cvtColor(cv.imread(str(path)), cv.COLOR_BGR2RGB)
    faces, poses, mask = detector.analyze(rgb).for_image(rgb)
    rgb16 = np.clip(rgb, 2, 253).astype(np.uint16) * 256 + 127
    rgb16.flags.writeable = mask.flags.writeable = False
    return rgb16, faces, poses, mask


def apply(module, fixture, params):
    rgb, faces, poses, mask = fixture
    out = module.apply(rgb, faces, poses, dict(_parts=mask, **params))
    assert out.dtype == np.uint16 and out.shape == rgb.shape
    return out


def all_controls(portrait, body):
    for m in (skin, geometry):
        rows = [r for g in m.GROUPS.values() for r in g]
        for sample in portrait, body:
            source = sample[0]
            assert np.array_equal(apply(m, sample, {r[0]: 0 for r in rows}), source)
            for column in (2, 3):
                apply(m, sample, {r[0]: r[column] for r in rows})
        for key, *_ in rows:
            sample = body if key in geometry.BODY_KEYS else portrait
            out = apply(m, sample, {key: 75})
            active = out != sample[0]
            assert active.any(), key
            assert np.any(out[active] % 257), f"{key} collapsed to an 8-bit output"
        print(f"{m.__name__}: {len(rows)} single adjustments, exact zero, both extremes passed")


def one_code(module, sample, params):
    """Two inputs differing by one native code value share the same 8-bit values."""
    source = sample[0]
    brighter = source + 1
    assert np.array_equal(source >> 8, brighter >> 8)
    assert np.array_equal((source + 128) // 257, (brighter + 128) // 257)
    left = apply(module, sample, params)
    right = apply(module, (brighter, *sample[1:]), params)
    active = (cv.absdiff(source, left) > 160) & (left > 20) & (left < 65515)
    assert active.sum() > 200
    ratio = (left[active] != right[active]).mean()
    assert ratio > 0.70, (params, ratio)
    print(f"{next(iter(params))}: {ratio:.1%} of adjusted channels respond to +1/65535")


def sub_code_texture(portrait):
    """Verify that processing can *change* detail entirely below an 8-bit step."""
    rgb, faces, poses, mask = portrait
    y, x = np.indices(mask.shape, dtype=np.int16)
    pattern = ((x + y) % 2) * 120 - 60
    # Choose the middle of a single code bin on each channel.
    subtle = (np.uint16([147, 128, 115]) * 257 + pattern[:, :, None]).astype(np.uint16)
    for quantized in (subtle >> 8, (subtle + 128) // 257):
        assert np.all(quantized == quantized[0, 0])
    sample = subtle, faces, poses, mask
    smooth = apply(skin, sample, {"smooth": 80})
    moved = apply(geometry, sample, {"slim": 80})
    for out in smooth, moved:
        assert np.any(out[mask == 3] != subtle[mask == 3])
        assert np.array_equal(out[mask == 0], subtle[mask == 0])
    assert np.std(smooth[mask == 3, 0]) < np.std(subtle[mask == 3, 0]) * 0.96
    print("Sub-code checkerboard: smoothing reduced contrast, warp moved detail, background intact")


def protected_sampling(portrait):
    """Recolour only labelled obstructions, leaving the skin signal identical."""
    face = portrait[1][0]
    face = face - face[[10, 152]].mean(axis=0) + 145
    labels = np.full((290, 290), 3, np.uint8)
    for label, cheek in ((1, 205), (5, 425)):  # a strand of hair and an accessory
        x, y = np.rint(face[cheek]).astype(int)
        labels[y - 15 : y + 15, x - 1 : x + 2] = label
    lines = labels != 3
    near = ~lines & (cv.dilate(lines.astype(np.uint8), np.ones((13, 13), np.uint8)) > 0)
    yy, xx = np.indices(labels.shape)
    detail = np.where((xx + yy // 2) % 3 == 0, -3000, 1500)
    base = (np.array([42093, 34502, 30481]) + detail[..., None]).astype(np.uint16)

    def sample(hair, accessory):
        frame = base.copy()
        frame[labels == 1], frame[labels == 5] = hair, accessory
        frame.flags.writeable = False
        return frame, [face], [], labels

    dark, bright = [1546, 3188, 6501], [57825, 62042, 64065]
    a, b = sample(dark, bright), sample(bright, dark)
    for key in ("smooth", "texture", "wrinkle", "even_skin", "blemish"):
        params = {key: 85}
        left, right = apply(skin, a, params), apply(skin, b, params)
        for out, src in ((left, a[0]), (right, b[0])):
            assert np.array_equal(out[lines], src[lines]), key
            assert np.mean(cv.absdiff(out, src)[near] > 128) > 0.1, key
        # Within six pixels of either line, allow at most 1/4 of an 8-bit step.
        leak = cv.absdiff(left, right)[near].max()
        assert leak <= 64, (key, leak)
        if key == "smooth":
            assert np.array_equal(left, apply(skin, a, dict(params, protect_skin=True)))
            assert not np.array_equal(left, apply(skin, a, dict(params, protect_skin=False)))
    print("Hair and accessories unchanged, neighbouring skin isolated from their colours")


def check_strips():
    # A whole-frame uniform flow has an analytical inverse field. Compare
    # against one unstriped remap, including the rows across strip boundaries.
    h, w = 673, 149
    frame = np.random.default_rng(6253).integers(0, 65536, (h, w, 3), dtype=np.uint16)
    for speed in (-0.075, 0.075):
        test = frame.copy()
        flow = geometry._Flow(test, (0, 0), 150, (1, 0), (0, 0, w, h), 200, None)
        flow.v.fill(speed)
        flow.commit(test, True)
        y, x = np.indices((h, w), dtype=np.float32)
        y -= 150 * speed / np.sqrt(1 + (speed / 0.16) ** 2)
        expected = cv.remap(frame, x, y, cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101)
        assert np.array_equal(test, expected), "Strip seam or accidental feedback"
    print("Both warp directions matched an unstriped 16-bit reference exactly")


def large_crop(portrait):
    # Exercise native-resolution correction bands beyond the 1320px analysis cap.
    rgb, faces, _, mask = portrait
    center = np.rint(faces[0][[152, 10]].mean(axis=0)).astype(int)
    x, y = center - 145
    crop = np.s_[y : y + 290, x : x + 290]
    enlarged = cv.resize(rgb[crop], None, fx=5, fy=5, interpolation=cv.INTER_LINEAR)
    labels = cv.resize(mask[crop], enlarged.shape[1::-1], interpolation=cv.INTER_NEAREST)
    landmarks = [(faces[0] - np.float32([x, y])) * 5]
    sample = enlarged, landmarks, [], labels
    out = apply(skin, sample, dict(whiten=30))
    assert np.array_equal(out[:5], enlarged[:5])
    assert out.mean() > enlarged.mean()
    print("Large portrait crop: correction bands applied, exterior samples identical")


def main(samples):
    cv.setNumThreads(2)
    detector = Detector()
    try:
        portrait = fixture(detector, samples / "portrait.jpg")
        pose = fixture(detector, samples / "pose.jpg")
    finally:
        detector.close()
    assert portrait[1] and pose[2]
    all_controls(portrait, pose)
    one_code(skin, portrait, dict(smooth=45, wrinkle=36, lip=28, whiten=22))
    one_code(skin, portrait, dict(hair_depth=40, body_whiten=25))
    one_code(geometry, portrait, dict(head_size=50, double_chin=65, slim=32))
    one_code(geometry, pose, dict(body_slim=35, posture=32))
    sub_code_texture(portrait)
    protected_sampling(portrait)
    check_strips()
    large_crop(portrait)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
