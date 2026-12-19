"""Test double-chin compression and background locking on portrait.jpg.

No photos or analysis caches are written. Pass the samples directory.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np

import geometry
from vision import Detector


def changed(a, b):
    return np.any(a != b, axis=2)


def main(samples):
    cv.setNumThreads(3)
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
    assert not contour[y - 1 : y + 1, x - 1 : x + 2].any()
    # With a downward-increasing ramp, compression below the stationary chin
    # should sample from farther down. The collar must not move.
    ramp = np.empty_like(img)
    ramp[:] = np.clip(np.arange(len(img))[:, None, None] - y + 120, 0, 255)
    compressed = edit(ramp, double_chin=100)
    neck = np.s_[y + 3 : y + 16, x - 3 : x + 4]
    assert compressed[neck].mean() > ramp[neck].mean()
    assert np.array_equal(compressed[mask == 4], ramp[mask == 4])
    print(f"Double chin: {contour.sum()} changed pixels; neck compressed, chin tip fixed")
    assert np.array_equal(original, img) and np.array_equal(old_labels, mask)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
