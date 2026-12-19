"""Offline regression tests for 16-bit layout, colour references and collages.

Synthetic 16-bit RGB and RGBA PNGs are made in a temporary directory. The
tests require no user photos, GUI session, models or network connection.
"""

import argparse
import json
from pathlib import Path
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np
import collage
import layout


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def png(path, rgb):
    order = cv.COLOR_RGB2BGR if rgb.shape[-1] == 3 else cv.COLOR_RGBA2BGRA
    ok, raw = cv.imencode(".png", cv.cvtColor(rgb, order))
    check(ok, "PNG encoder")
    path.write_bytes(raw.tobytes())
    return str(path)


def gray_ramp():
    return np.repeat(np.arange(65536, dtype=np.uint16).reshape(256, 256, 1), 3, axis=2)


def check_precision():
    source = gray_ramp()
    saved = source.copy()
    reference = json.loads(json.dumps(layout.palette(source), allow_nan=False))
    for p in (
        {},
        {"palette": reference},
        {"palette": reference, "palette_mix": -60},
        {"caption": "16 位", "caption_fade": 100},
        {"backdrop": 1},
        {"_parts": np.zeros((64, 64), np.uint8), "backdrop": 2},
    ):
        image = layout.apply(layout.prepare(source, p), p)
        np.testing.assert_array_equal(image, saved)
    np.testing.assert_array_equal(collage.apply(source, {}), saved)
    np.testing.assert_array_equal(layout.apply(source, {"mirror": 1}), source[:, ::-1])
    np.testing.assert_array_equal(layout.apply(source, {"rotation": 1}), np.rot90(source, -1))
    # A small midtone change must leave many more than 256 levels in place.
    shifted = np.minimum(source.astype(np.int32) + 723, 65535).astype(np.uint16)
    transferred = layout.apply(source, {"palette": layout.palette(shifted)})
    distinct = len(np.unique(transferred[..., 1]))
    check(distinct > 60000 and transferred.mean() > source.mean(), "Reference grade quantized")
    restored = layout._from_lab(layout._lab(source), source.dtype)
    error = int(cv.absdiff(restored, source).max())
    check(error <= 1, "D65 Lab round trip")
    np.testing.assert_array_equal(source, saved)
    print(
        f"Gray ramp: 65,536 unchanged codes, {distinct:,} after reference grade, "
        f"Lab round-trip maximum error {error}/65535"
    )


def check_alpha(root):
    # At default scale the overlay has exactly the original dimensions.
    frame = np.full((200, 200, 3), [31011, 15501, 54241], np.uint16)
    rgba = np.full((52, 52, 4), [4364, 27836, 39717, 0], np.uint16)
    rgba[..., 3] = np.linspace(0, 65535, rgba.shape[1], dtype=np.uint16)
    rgba[0, :4, 3] = [1, 2, 65490, 65535]
    path = png(root / "透明 16.png", rgba)
    actual = layout.apply(frame, {"sticker": path})
    a = rgba[..., 3:4].astype(np.float64) / 65535
    expected = np.rint((1 - a) * frame[:52, :52] + a * rgba[..., :3]).astype(np.uint16)
    error = int(cv.absdiff(actual[74:126, 74:126], expected).max())
    check(error <= 1, "Fractional 16-bit sticker opacity")
    np.testing.assert_array_equal(actual[:74], frame[:74])
    np.testing.assert_array_equal(
        layout.apply(frame, {"sticker": path, "sticker_fade": 100}), frame
    )
    # Invisible, highly saturated RGB must never contaminate the rotated edge.
    rgba[..., :3] = [65535, 0, 0]
    rgba[..., 3] = 0
    rgba[10:42, 10:42] = [0, 63457, 13453, 65535]
    path = png(root / "premultiply.png", rgba)
    dark = np.zeros_like(frame)
    rotated = layout.apply(dark, {"sticker": path, "sticker_size": 41, "sticker_angle": 27})
    check(not rotated[..., 0].any() and rotated[..., 1].max() > 61000, "Transparent colour bleed")
    print(f"16-bit RGBA: maximum compositing error {error}/65535, no transparent red fringe")


def check_modes(root):
    rng = np.random.default_rng(42)
    rgb = rng.integers(0, 65536, (192, 240, 3), dtype=np.uint16)
    saved = rgb.copy()
    companion = np.flip(rgb, axis=2).copy()
    tile = png(root / "test tile 16.png", companion)
    cutout = np.zeros(rgb.shape[:2], np.uint8)
    cutout[48:148, 48:190] = 3
    mask_ref = cutout.copy()
    bg = dict(backdrop=5, background=tile, _parts=cutout)
    result = layout.prepare(rgb, bg)
    np.testing.assert_array_equal(result[:24], companion[:24])
    np.testing.assert_array_equal(result[70:100, 70:100], rgb[70:100, 70:100])
    np.testing.assert_array_equal(layout.prepare(rgb, dict(bg, backdrop=1))[0, 0], [65535] * 3)
    np.testing.assert_array_equal(
        layout.apply(rgb, dict(frame=100, frame_color=7))[0, 0], np.array([238, 202, 119]) * 257
    )
    paired = dict(tiles=[tile])
    reference = np.hstack((rgb, companion))
    np.testing.assert_array_equal(collage.apply(rgb, paired), reference)
    # The cache key must include the bit depth, even for the same path and size.
    preview = (rgb // 257).astype(np.uint8)
    check(collage.apply(preview, paired).dtype == np.uint8, "8-bit preview depth")
    np.testing.assert_array_equal(collage.apply(rgb, paired), reference)
    rgba = np.full((61, 43, 4), [52103, 18232, 30011, 36741], np.uint16)
    common = dict(
        bg,
        caption="影像\n16 bit",
        sticker=png(root / "overlay.png", rgba),
        palette=layout.palette(companion),
        frame=45,
        crop_zoom=19,
        sticker_angle=10,
        caption_angle=-12,
    )
    settings = {
        key: 37
        for module in (layout, collage)
        for rows in module.GROUPS.values()
        for key, *_ in rows
    }
    settings.update(common, tiles=[tile, tile], tile_ratio=2, tile_color=7, tile_layout=3)

    def verify(out, label):
        check(out.dtype == np.uint16 and out.ndim == 3 and out.shape[2] == 3, label)
        check(np.mean((out % 257) != 0) > 0.10, label + " lost sub-byte information")

    def render(p):
        return layout.apply(layout.prepare(rgb, p), p)

    verify(collage.apply(render(settings), settings), "Combined settings")
    count = 0
    for module, call in ((layout, render), (collage, lambda p: collage.apply(rgb, p))):
        for choices in module.CHOICES.values():
            for key, values in choices.items():
                for index in range(len(values)):
                    verify(call(dict(settings, **{key: index})), key)
                    count += 1
        for group in module.GROUPS.values():
            for key, _, low, high, default in group:
                for value in (low, high):
                    if value != default:
                        verify(call(dict(settings, **{key: value})), key)
                        count += 1
    np.testing.assert_array_equal(rgb, saved)
    np.testing.assert_array_equal(cutout, mask_ref)
    print(f"16-bit backgrounds, captions, framing and collages: {count} menu/endpoint cases passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--temp-dir", type=Path)
    args = parser.parse_args()
    cv.setNumThreads(2)
    check_precision()
    with tempfile.TemporaryDirectory(dir=args.temp_dir) as tmp:
        check_alpha(Path(tmp))
        check_modes(Path(tmp))
