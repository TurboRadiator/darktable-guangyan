"""Offline collage tests. Pass a directory with portrait.jpg and pose.jpg.

Temporary generated tiles are automatically removed. No user library or
configuration is read, and the supplied JPEGs are only opened for reading.
"""

import argparse
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np
from PIL import Image, ImageCms

import collage


def check_modes(folder):
    photo = folder / "portrait.jpg"
    pose = folder / "pose.jpg"
    rgb = cv.cvtColor(cv.imread(str(photo)), cv.COLOR_BGR2RGB)
    rgb = cv.resize(rgb, (240, 300))
    before = rgb.copy()
    assert collage.apply(rgb, {}) is rgb
    assert collage.apply(rgb, {"tiles": []}) is rgb
    p = {"tiles": [str(pose)]}
    base = collage.apply(rgb, p)
    assert base.shape == (300, 480, 3)
    assert np.array_equal(base[:, :240], rgb)
    assert not np.array_equal(base[:, 240:], rgb)
    assert collage.apply(rgb, dict(p, tile_layout=2)).shape == (600, 240, 3)
    assert collage.apply(rgb, dict(p, tile_ratio=1)).shape == (240, 480, 3)
    assert not np.array_equal(collage.apply(rgb, dict(p, tile_fit=1)), base)
    for key, *_ in collage.GROUPS["拼图"]:
        assert not np.array_equal(collage.apply(rgb, dict(p, **{key: 80})), base), key
    backgrounds = set()
    for i in range(len(collage.CHOICES["拼图"]["tile_color"])):
        out = collage.apply(rgb, dict(p, tile_color=i, tile_gap=50, tile_round=80, tile_margin=25))
        backgrounds.add(tuple(out[0, 0]))
    assert len(backgrounds) == 8
    for i in range(len(collage.CHOICES["拼图"]["tile_ratio"])):
        out = collage.apply(rgb, dict(p, tile_ratio=i))
        assert out.size and out.dtype == np.uint8
    assert np.array_equal(before, rgb)
    try:
        collage.apply(rgb, dict(tiles=[str(pose)] * 9))
    except ValueError:
        pass
    else:
        raise AssertionError("Expected the nine-additional-file limit to be enforced")
    print(
        "Modes: default photo, crop, fit, nine ratios, three sliders and eight backgrounds passed."
    )


def check_positions(folder):
    palette = [(20 + i * 20, 120 - i * 8, 50 + i * 15) for i in range(9)]
    rgb = np.full((180, 144, 3), palette[0], np.uint8)
    tiles = []
    for i, color in enumerate(palette[1:]):
        path = folder / f"tile {i}.png"
        Image.new("RGB", (48, 60), color).save(path)
        tiles.append(str(path))
    for mode in range(7):
        for count in range(2, 10):
            params = dict(tiles=tiles[: count - 1], tile_layout=mode, tile_gap=20, tile_margin=15)
            out = collage.apply(rgb, params)
            width, height, boxes = collage._canvas(rgb.shape, count, params)
            assert out.shape == (height, width, 3)
            assert len(boxes) == count
            for index, (x, y, r, b) in enumerate(boxes):
                center = out[(y + b) // 2, (x + r) // 2]
                assert np.array_equal(center, palette[index]), (mode, count, index)
            if mode in (3, 4):
                sizes = [(b - y) * (r - x) for x, y, r, b in boxes]
                assert sizes[0] > max(sizes[1:])
    grid = collage.apply(rgb, dict(tiles=tiles))
    assert grid.shape == (540, 432, 3)
    for i, color in enumerate(palette):
        row, col = divmod(i, 3)
        assert np.all(grid[row * 180 : (row + 1) * 180, col * 144 : (col + 1) * 144] == color)
    print(
        "Placement: seven arrangements with two through nine images and a seamless 3x3 grid passed."
    )


def check_orientation(folder):
    rgb = np.zeros((90, 60, 3), np.uint8)
    image = np.zeros((60, 90, 3), np.uint8)
    image[:, :45] = [199, 12, 22]
    image[:, 45:] = [0, 155, 255]
    exif = Image.Exif()
    exif[274] = 6
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    for extension in ("png", "jpg"):
        path = folder / ("rotated." + extension)
        Image.fromarray(image).save(path, exif=exif, icc_profile=profile)
        result = collage.apply(rgb, dict(tiles=[str(path)]))
        assert np.allclose(result[12, 90], image[0, 0], atol=4)
        assert np.allclose(result[78, 90], image[0, -1], atol=4)
    print("File conversion: EXIF orientation and embedded sRGB on PNG and JPEG passed.")


def check_limits():
    for shape in ((12000, 8000, 3), (100, 60000, 3), (1, 1, 3), (4000, 6000, 3)):
        for mode in range(7):
            for ratio in range(9):
                p = dict(tile_layout=mode, tile_ratio=ratio, tile_gap=100, tile_margin=100)
                width, height, boxes = collage._canvas(shape, 9, p)
                assert max(width, height) <= 8192 and width * height <= 24_000_000
                assert all(0 <= l < r <= width and 0 <= t < b <= height for l, t, r, b in boxes)
    print("Limits: 252 dimension plans fit both the longest-side and pixel budget.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    folder = parser.parse_args().samples
    cv.setNumThreads(3)
    check_modes(folder)
    check_limits()
    with tempfile.TemporaryDirectory() as working:
        check_positions(Path(working))
        check_orientation(Path(working))


if __name__ == "__main__":
    main()
