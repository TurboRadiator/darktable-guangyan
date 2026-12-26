"""Test double-chin compression and background locking on portrait.jpg.

Pass the samples directory or --synthetic for the photo-free geometry tests.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform in ("win32", "darwin"):
    from native.runtime import prepare_environment

    prepare_environment()
else:
    sys.path.insert(1, str(ROOT / "lib"))

import cv2 as cv
import numpy as np

import geometry
from vision import Detector


def changed(a, b):
    return np.any(a != b, axis=2)


def measure_fold(angle):
    """Track positions in a local jaw frame, independently of any illumination gain."""
    rad = np.deg2rad(angle)
    axes = np.float32([[np.cos(rad), np.sin(rad)], [-np.sin(rad), np.cos(rad)]])
    center, scale = np.float32([220, 315]), 256
    face = np.zeros((478, 2), "f")
    face[[10, 17, 234, 454, 33, 263]] = [
        [0, -1.23], [0, -0.19], [-0.5, -0.6], [0.5, -0.6], [-0.25, -0.68], [0.25, -0.68]
    ]
    edge = [172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397]
    u = np.linspace(-0.4, 0.4, len(edge))
    face[edge] = np.column_stack([u, -1.3 * u * u])
    landmarks = center + (face * scale) @ axes
    y, x = np.indices((490, 490), dtype="f")
    dx, dy = np.moveaxis((np.stack((x, y), axis=-1) - center) @ axes.T / scale, -1, 0)
    mask = np.where(dy <= 0.25, np.where(dy > 0, 2, 3), 4).astype("u1")
    mask[abs(dx) > 0.35] = 1
    mask[abs(dx) > 0.40] = 0
    fixed = (dy < -0.17) | ~np.isin(mask, [2, 3])
    # R/G records source position. Relighting alone cannot pass this test.
    ramp = np.full((*dx.shape, 3), 30000, dtype=np.uint16)
    ramp[..., 0] = np.clip(30000 + dy * 65000, 0, 65535)
    axis = np.arange(-32, 53, dtype="f") / scale
    xy = (center + np.outer(axis * scale, axes[1]))[None]
    widths = []
    for level in (0, 25, 50, 75, 100):
        frame = geometry.apply(ramp, [landmarks], [], dict(double_chin=level, _parts=mask))
        assert frame.dtype == np.uint16 and np.array_equal(frame[fixed], ramp[fixed])
        line = cv.remap(frame, xy, None, cv.INTER_LINEAR)[0].astype("f")
        moved = (line[:, 0] / line[:, 1] - 1) * 30000 / 65000
        assert np.all(np.diff(moved) > 0), "Folded or reversed warp"
        top, tip, bottom = np.interp([-0.022, 0, 0.052], moved, axis)
        widths.append(bottom - top)
    assert np.all(np.diff(widths) < 0)
    assert 0.35 < widths[-1] / widths[0] < 0.70
    assert 0.01 < -tip < 0.045 and top < -0.03, "Must reach just above the mesh"
    # Uniform skin must not acquire a painted stripe. A covered neck must
    # not cause movement of the visible face above it.
    flat = np.full_like(ramp, 30000)
    even = geometry.apply(flat, [landmarks], [], dict(double_chin=100, _parts=mask))
    assert np.array_equal(even, flat)
    scarf = np.where(dy > -0.07, 4, mask).astype("u1")
    covered = geometry.apply(ramp, [landmarks], [], dict(double_chin=100, _parts=scarf))
    assert np.array_equal(covered, ramp)
    print(f"Jaw at {angle} degrees, fold widths (face units): {np.round(widths, 4)}")
    return widths


def main(samples):
    cv.setNumThreads(3)
    front = measure_fold(0)
    for angle in (-20, 20):
        assert np.allclose(measure_fold(angle), front, atol=0.003)
    if samples is None:
        return
    img = cv.cvtColor(cv.imread(str(samples / "portrait.jpg")), cv.COLOR_BGR2RGB)
    detector = Detector()
    try:
        faces, poses, mask = detector.analyze(img).for_image(img)
    finally:
        detector.close()
    assert len(faces) == 1 and np.any(mask == 0)
    original, old_labels = img.copy(), mask.copy()

    def edit(frame=img, **params):
        return geometry.apply(frame, faces, poses, dict(_parts=mask, **params))

    assert np.array_equal(img, edit(head_size=0, double_chin=0))
    protected = edit(head_size=80)
    unlocked = edit(head_size=80, protect_bg=False)
    assert np.array_equal(protected, edit(head_size=80, protect_bg=True))
    outside = mask == 0
    before = np.count_nonzero(changed(unlocked, img) & outside)
    inside = np.count_nonzero(changed(protected, img) & ~outside)
    assert before > 0 and inside > 0
    for result in (protected, edit(head_size=-60), edit(head_size=55, body_slim=40, posture=35)):
        assert np.array_equal(img[outside], result[outside])
    print(f"Small head: {inside} foreground pixels changed; outside, {before} unlocked, 0 locked")

    # A perfectly uniform background allows an exact check for disocclusion.
    # After contraction some formerly occupied pixels should match the backdrop.
    solid = np.zeros_like(img)
    solid[outside] = [20, 50, 180]
    solid[~outside] = [200, 150, 100]
    smaller = edit(solid, head_size=80)
    uncovered = np.count_nonzero(~outside & np.all(smaller == [20, 50, 180], axis=2))
    assert uncovered > 0 and np.array_equal(smaller[outside], solid[outside])
    print(f"Edge extension: {uncovered} vacated pixels filled from the solid backdrop")

    reduced = edit(double_chin=75)
    contour = changed(img, reduced)
    assert contour.any() and not np.any(contour & outside)
    assert not np.array_equal(reduced, edit(chin=-75))
    assert not np.array_equal(reduced, edit(jaw_lift=75))
    x, y = np.rint(faces[0][152]).astype(int)
    mouth = int(faces[0][17, 1])
    assert not contour[:mouth].any()
    assert contour[y - 1 : y + 1, x - 1 : x + 2].any()
    assert not contour[~np.isin(mask, [2, 3])].any()
    # The upper neck should sample from farther down. The collar must not move.
    ramp = np.empty_like(img)
    ramp[:] = np.clip(np.arange(len(img))[:, None, None] - y + 120, 0, 255)
    compressed = edit(ramp, double_chin=100)
    neck = np.s_[y + 3 : y + 16, x - 3 : x + 4]
    assert compressed[neck].mean() > ramp[neck].mean()
    assert np.array_equal(compressed[mask == 4], ramp[mask == 4])
    print(f"Double chin: {contour.sum()} changed pixels, upper neck compressed, collar fixed")
    assert np.array_equal(original, img) and np.array_equal(old_labels, mask)


if __name__ == "__main__":
    main(None if sys.argv[1] == "--synthetic" else Path(sys.argv[1]))
