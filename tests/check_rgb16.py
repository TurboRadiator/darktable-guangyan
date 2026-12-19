"""Lossless RGB16 pipeline, ICC, brush precision, LUTs and verified exports.

Supply a disposable parent directory with enough space for the TIFF fixtures.
The ARW extension tests routing only. No raw image data is distributed.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import cv2 as cv
import numpy as np
from PIL import Image
import engine
import export_copy
import profiles
import rgbio
import lut3d
from vision import Analysis


def metadata(path):
    return json.loads(
        subprocess.check_output(["exiftool", "-config", "", "-j", "-n", "-G1", str(path)])
    )[0]


def check(folder):
    x = np.arange(65536, dtype="u2").reshape(256, 256)
    frame = np.stack((x, x.T, 65535 - x), axis=-1)
    original = frame.copy()
    empty = Analysis([], [], np.zeros(x.shape, np.uint8))
    assert np.array_equal(frame, engine.render(frame, empty, {}))
    assert np.array_equal(frame, rgbio.convert16(frame, rgbio.SRGB))
    for n in (2, 17, 33, 65):
        grid = lut3d.grid(n)
        assert np.array_equal(frame, lut3d.apply(frame, grid))
        assert np.array_equal(frame[..., ::-1], lut3d.apply(frame, grid[..., ::-1]))
    for keys in profiles.collections().values():
        for key in keys:
            processed = engine.render(frame, empty, dict(profile=key))
            assert processed.dtype == np.uint16 and not np.array_equal(processed, frame), key
            assert np.unique(processed).size > 5000, key
    for tool in range(1, len(engine.TOOLS)):
        stroke = [tool, 62, 70, [[0.33, 0.45], [0.56, 0.60]], [40, 200, 119]]
        out = engine.brush(frame, original, [stroke])
        assert out.dtype == frame.dtype and np.array_equal(out[:50], frame[:50])
        assert np.unique(out[110:164, 86:156]).size > 256
    assert np.array_equal(frame, original)
    file = folder / "模拟位置 %.jpg"
    Image.new("RGB", (42, 36)).save(file, format="JPEG")
    subprocess.run(
        [
            "exiftool",
            "-config",
            "",
            "-overwrite_original",
            "-Make=Test Camera",
            "-Model=Test A",
            "-LensModel=50mm",
            "-ISO=400",
            "-GPSLatitude=12.34",
            "-GPSLatitudeRef=S",
            "-GPSLongitude=56.78",
            "-GPSLongitudeRef=W",
            str(file),
        ],
        check=True,
        stdout=subprocess.PIPE,
    )
    file = file.rename(file.with_suffix(".ARW"))
    before = file.read_bytes()
    for fmt in ("png", "tiff"):
        dest = engine.save_copy(frame, file, fmt=fmt, depth=16)
        decoded, profile = rgbio.read_with_profile(dest)
        assert np.array_equal(decoded, frame) and profile == rgbio.SRGB
        assert np.unique(decoded[..., 1]).size == 65536
        tags = metadata(dest)
        assert tags["ExifIFD:LensModel"] == "50mm" and tags["ExifIFD:ISO"] == 400
        assert tags["Composite:GPSLatitude"] == -12.34 and tags["Composite:GPSLongitude"] == -56.78
        assert json.loads(tags["XMP-guangyan:RawMetadata"]) == export_copy._arw_record(file)
        clean = engine.save_copy(frame, file, fmt=fmt, metadata=False)
        assert np.array_equal(rgbio.read(clean), frame)
        assert not any(k.startswith(("GPS:", "XMP-guangyan:", "ExifIFD:")) for k in metadata(clean))
        short = engine.save_copy(frame, file, fmt=fmt, depth=8, metadata=False)
        assert np.array_equal(rgbio.read(short), rgbio.to8(frame))
    assert rgbio.read(engine.save_copy(frame, file, fmt="jpg")).dtype == np.uint8
    try:
        engine.save_copy(rgbio.to8(frame), file, depth=16)
    except ValueError:
        pass
    else:
        raise AssertionError("up-cast 8-bit pixels presented as a high precision render")
    names = set(folder.iterdir())
    with patch.object(export_copy.cv, "imread", return_value=np.zeros_like(frame)):
        try:
            engine.save_copy(frame, file, metadata=False)
        except OSError:
            pass
        else:
            raise AssertionError("Corrupt RGB was published")
    assert set(folder.iterdir()) == names and file.read_bytes() == before
    print(
        "16-bit: 65536 codes per channel exact in TIFF and PNG, LUTs, brushes, GPS, ICC, privacy and rejection of corruption passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=Path(sys.argv[1])) as tmp:
        check(Path(tmp))
