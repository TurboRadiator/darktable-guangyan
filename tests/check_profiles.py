"""Check the profile picker, full render pipeline and portable LUT export."""

from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]
import numpy as np
from PIL import Image, ImageCms

import profiles
import engine
from vision import Analysis


def check(folder):
    rng = np.random.default_rng(202612)
    rgb = rng.integers(0, 256, (57, 91, 3), dtype="u1")
    original = rgb.copy()
    empty = Analysis([], [], np.zeros(rgb.shape[:2], dtype="u1"))
    path = folder / "效果 35.cube"
    seen = set()
    rgb16 = rng.integers(0, 65536, rgb.shape, dtype="u2")
    for entries in profiles.collections().values():
        for key in entries:
            p = {"profile": key}
            out = engine.render(rgb, empty, p)
            assert np.array_equal(out, profiles.apply(rgb, p))
            assert not np.array_equal(rgb, out)
            assert out.tobytes() not in seen, key
            seen.add(out.tobytes())
            assert np.array_equal(rgb, profiles.apply(rgb, dict(p, lut_strength=0)))
            p["lut_strength"] = 35
            profiles.export(path, p)
            reloaded = engine.render(rgb, empty, {"cube_path": str(path)})
            assert np.array_equal(reloaded, profiles.apply(rgb, p)), key
            reloaded16 = engine.render(rgb16, empty, {"cube_path": str(path)})
            expected16 = profiles.apply(rgb16, p).astype("i4")
            assert reloaded16.dtype == rgb16.dtype
            assert np.max(np.abs(reloaded16 - expected16)) <= 1, key
    assert np.array_equal(rgb, original)
    assert len(seen) >= len(profiles.CAMERA) + len(profiles.FILM)
    print(f"{len(seen)} unique profile outputs and 8/16-bit 35% baked LUTs passed.")
    # Both tagged sRGB and untagged RGB must preserve the code values.
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
    img = folder / "input.png"
    Image.fromarray(rgb).save(img, icc_profile=srgb.tobytes())
    assert np.array_equal(rgb, engine.read(img))
    Image.fromarray(rgb).save(img)
    assert np.array_equal(rgb, engine.read(img))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
