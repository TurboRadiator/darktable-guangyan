"""Numerical checks for layout and filter endpoints, complementary to check_effects.

Pass the directory containing portrait.jpg and pose.jpg. These tests run offline,
attribute no aesthetic rating, and create only a temporary transparent sticker.
Use the plugin's Python environment without -O.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np
from PIL import Image

import filters
import geometry
import layout
import skin


def sliders(module):
    return [row for group in module.GROUPS.values() for row in group]


def read(path):
    frame = cv.imread(str(path))
    if frame is None:
        raise ValueError(f"Missing sample: {path.name}")
    return cv.cvtColor(frame, cv.COLOR_BGR2RGB)


def check_names():
    keys = [key for m in (skin, geometry, filters, layout) for key, *_ in sliders(m)]
    keys += [key for group in layout.CHOICES.values() for key in group]
    assert len(set(keys)) == len(keys), "Duplicate parameter name"


def check_filters(rgb, mask):
    before, initial_mask = rgb.copy(), mask.copy()
    for key in filters.PART_KEYS:
        for missing in (None, np.zeros_like(mask)):
            result = filters.apply(rgb, {key: 100, "_parts": missing})
            assert np.array_equal(result, before), key
    count = 0
    for key, _, low, high, default in sliders(filters):
        for value in (low, high):
            if value == default:
                continue
            result = filters.apply(rgb, {key: value, "_parts": mask})
            assert result.shape == rgb.shape and result.dtype == np.uint8
            assert not np.array_equal(result, before), (key, value)
            count += 1
    assert np.array_equal(before, rgb) and np.array_equal(initial_mask, mask)
    print(f"Filters: {count} non-default endpoints changed pixels. Missing masks preserved RGB.")

    rng = np.random.default_rng(7)
    params = {key: 65 for key, *_ in sliders(filters)}
    for shape in ((1, 1), (24, 17), (120, 80), (497, 514)):
        frame = rng.integers(0, 256, (*shape, 3), dtype=np.uint8)
        settings = dict(params, _parts=np.ones(shape, np.uint8), look=4)
        first = filters.apply(frame, settings)
        second = filters.apply(frame, settings)
        assert first.shape == frame.shape and first.dtype == np.uint8
        assert np.array_equal(first, second), "Randomness must be repeatable"
    print("Filters: all controls enabled together on four dimensions, including 1x1.")


def check_layout(rgb, mask, reference, sticker):
    before, initial_mask = rgb.copy(), mask.copy()
    palette = json.loads(json.dumps(layout.palette(read(reference)), allow_nan=False))
    assert len(json.dumps(palette)) < 1024, "Expected compact statistics"
    stamp = np.zeros((80, 80, 4), dtype=np.uint8)
    cv.circle(stamp, (40, 40), 30, (233, 100, 100, 180), -1)
    Image.fromarray(stamp).save(sticker)
    common = dict(
        caption="\u65c5\u884c\u9014\u4e2d\nGlacier 2026",
        sticker=str(sticker),
        background=str(reference),
        backdrop=5,
        crop=1,
        palette=palette,
        _parts=mask,
        frame=20,
    )

    def render(settings):
        result = layout.apply(layout.prepare(rgb, settings), settings)
        assert np.array_equal(rgb, before) and np.array_equal(mask, initial_mask)
        assert result.ndim == 3 and result.shape[2] == 3 and result.dtype == np.uint8
        return result

    for settings in (
        {},
        dict(palette=palette, palette_mix=-60),
        dict(backdrop=1),
        dict(backdrop=5, _parts=mask),
        dict(backdrop=1, _parts=np.zeros_like(mask)),
        dict(sticker=str(sticker), sticker_fade=100),
        dict(caption="Original", caption_fade=100),
    ):
        assert np.array_equal(render(settings), before), list(settings)

    assert not np.array_equal(render(dict(palette=palette)), before)
    white = render(dict(backdrop=1, _parts=mask))
    assert np.array_equal(white[0, 0], [255, 255, 255])
    assert np.array_equal(white[245:300, 180:210], before[245:300, 180:210])
    assert render(dict(common, crop=7)).shape == (413, 295, 3)
    assert render(dict(common, crop=8)).shape == (579, 413, 3)
    assert np.array_equal(render(dict(mirror=1)), rgb[:, ::-1])
    assert np.array_equal(render(dict(rotation=1)), np.rot90(rgb, k=-1))
    print("Layout: identity, palette, masks, fixed portrait sizes, rotation and mirror passed.")

    options_checked = 0
    for choices in layout.CHOICES.values():
        for key, options in choices.items():
            results = set()
            for index in range(len(options)):
                image = render(dict(common, **{key: index}))
                results.add((image.shape, sha256(image.tobytes()).digest()))
            assert len(results) == len(options), key
            options_checked += len(options)
    endpoints_checked = 0
    controls = dict(common, crop_zoom=30, frame=10)
    baseline = render(controls)
    for key, _, low, high, default in sliders(layout):
        for endpoint in (low, high):
            if endpoint == default:
                continue
            result = render(dict(controls, **{key: endpoint}))
            assert not np.array_equal(result, baseline), (key, endpoint)
            endpoints_checked += 1
    print(
        f"Layout: {options_checked} menu choices distinct within each menu, "
        f"{endpoints_checked} non-default endpoints changed output."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    folder = parser.parse_args().samples
    cv.setNumThreads(3)
    # A known rectangular silhouette makes the compositing assertions
    # independent of model revisions and the camera angle in the sample.
    rgb = cv.resize(read(folder / "portrait.jpg"), (440, 550))
    mask = np.zeros(rgb.shape[:2], np.uint8)
    mask[150:, 130:300] = 3
    check_names()
    check_filters(rgb, mask)
    with tempfile.TemporaryDirectory() as temp:
        check_layout(rgb, mask, folder / "pose.jpg", Path(temp) / "stamp.png")


if __name__ == "__main__":
    main()
