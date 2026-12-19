"""Offline 3D LUT checks using an independent cube fixture and synthetic RGB.

The timing report is for the current machine. It is not a pass/fail threshold.
No external image or model is needed.
"""

import argparse
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import numpy as np
import lut3d


# Hand-authored corner values for the cyclic channel permutation (G,B,R).
# These are independent of grid(), save_cube() and the reference evaluator.
RED_FIRST = """# test fixture
TITLE "Corner rotation"
LUT_3D_SIZE 2
DOMAIN_MIN 0 0 0
DOMAIN_MAX 1.0 1.0 1.0
 0  0  0
 0  0  1  # red input
 1  0  0  # green input
 1  0  1
 0  1  0  # blue input
 0  1  1
 1  1  0
 1  1  1
"""


def require(ok, label):
    if not ok:
        raise AssertionError(label)


def invalid(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(f"Expected rejection by {fn.__name__}")


def reference(pixels, table, strength):
    """Independent float64 interpolation, reducing one dimension at a time."""
    data = table.astype(np.float64)
    coords = pixels.astype(np.float64) / 255.0 * (len(table) - 1)
    lower = coords.astype(np.int32)
    upper = np.minimum(lower + 1, len(table) - 1)
    fr, fg, fb = np.split(coords - lower, 3, axis=-1)

    def mix(a, b, weight):
        return a + weight * (b - a)

    def plane(b):
        def edge(g):
            return mix(data[lower[..., 0], g, b], data[upper[..., 0], g, b], fr)

        return mix(edge(lower[..., 1]), edge(upper[..., 1]), fg)

    result = mix(plane(lower[..., 2]), plane(upper[..., 2]), fb)
    mixed = mix(pixels.astype(np.float64), result * 255, strength / 100)
    return np.rint(np.clip(mixed, 0, 255)).astype(np.uint8)


def check_cube(root, rng):
    src = root / "红优先 测试.cube"
    src.write_bytes(RED_FIRST.replace("\n", "\r\n").encode("utf-8-sig"))
    rotation = lut3d.load_cube(src)
    pixels = rng.integers(0, 256, (16, 256, 3), dtype=np.uint8)
    np.testing.assert_array_equal(lut3d.apply(pixels, rotation), pixels[..., [1, 2, 0]])
    # Verify the exported row order without using the plugin parser.
    dest = root / "rotation.CUBE"
    lut3d.save_cube(dest, rotation, title="红绿蓝")
    rows = [s for s in dest.read_text(encoding="utf-8").splitlines() if s[0].isdigit()]
    expected = [s for s in RED_FIRST.splitlines() if s.startswith(" ")]
    np.testing.assert_array_equal(np.loadtxt(rows), np.loadtxt(expected))
    src.write_text(
        RED_FIRST.replace("DOMAIN_MIN 0 0 0\nDOMAIN_MAX 1.0 1.0 1.0", "LUT_3D_INPUT_RANGE 0 1"),
        encoding="utf-8",
    )
    np.testing.assert_array_equal(lut3d.load_cube(src), rotation)
    print(
        "Hand-authored red-first cube, UTF-8 BOM, CRLF, inline comments and exported order passed"
    )

    for n in (2, 17, 33, 65):
        table = rng.random((n, n, n, 3), dtype=np.float32) * 1.2 - 0.1
        table = table[::-1, :, :, :]
        lut3d.save_cube(dest, table)
        recovered = lut3d.load_cube(dest)
        require(recovered.dtype == np.float32, "Loaded table dtype")
        np.testing.assert_array_equal(recovered, table)
    print("Exact float32 round trips at 2, 17, 33 and 65 samples per axis")


def check_input(root):
    for n in (0, 1, 257, 3.5, True):
        invalid(lut3d.grid, n)
    rgb = np.zeros((2, 3, 3), dtype=np.uint8)
    identity = lut3d.grid(2)
    for bad in (None, rgb[:, :, 0], rgb.astype(np.float32), rgb[:0], rgb[:, :, :2]):
        invalid(lut3d.apply, bad, identity)
    for bad in (-1, 101, np.nan, np.inf, "50", True):
        invalid(lut3d.apply, rgb, identity, bad)
    for bad in (
        identity[..., :2],
        identity[:1],
        identity.astype(complex),
        np.full_like(identity, np.inf),
        np.full_like(identity, np.nan),
    ):
        invalid(lut3d.apply, rgb, bad)
    malformed = (
        "",
        "# no data",
        "LUT_3D_SIZE 33",
        "LUT_3D_SIZE 257\n0 0 0",
        RED_FIRST.replace("DOMAIN_MIN 0 0 0", "DOMAIN_MIN -1 0 0"),
        RED_FIRST.replace("DOMAIN_MAX 1.0 1.0 1.0", "DOMAIN_MAX 1 1 1.1"),
        "LUT_3D_INPUT_RANGE 0 255\n" + RED_FIRST,
        RED_FIRST.replace("LUT_3D_SIZE", "LUT_1D_SIZE"),
        RED_FIRST + "0 0 0\n",
        RED_FIRST.rsplit(" 1  1  1", 1)[0],
        RED_FIRST.replace(" 1  1  1", " 1 nan 0"),
        RED_FIRST.replace(" 1  1  1", " 1 2e50 3"),
        RED_FIRST.replace(" 1  1  1", " 1 1 2 extra"),
        RED_FIRST.replace(" 1  1  1", " 1 1"),
        "LUT_3D_SIZE 2\n" + RED_FIRST,
        RED_FIRST + "LUT_3D_SIZE 2\n",
        "X_UNKNOWN 4\n" + RED_FIRST,
        "#" * 4100 + "\n" + RED_FIRST,
    )
    src = root / "invalid.cube"
    for content in malformed:
        src.write_text(content, encoding="utf-8")
        invalid(lut3d.load_cube, src)
    stored = src.read_bytes()
    invalid(lut3d.save_cube, root / "wrong.jpg", identity)
    invalid(lut3d.save_cube, src, identity, 'bad"\nTITLE "injection')
    invalid(lut3d.save_cube, src, np.full_like(identity, np.nan))
    with patch.object(lut3d.os, "replace", side_effect=OSError("test I/O failure")):
        try:
            lut3d.save_cube(src, identity)
        except OSError:
            pass
        else:
            raise AssertionError("Commit error was swallowed")
    alias = root / "alias.cube"
    alias.symlink_to(src.name)
    invalid(lut3d.save_cube, alias, identity)
    require(
        src.read_bytes() == stored and not list(root.glob("*.part")),
        "Existing file or temporary file affected by failed write",
    )
    print(
        f"Input validation, {len(malformed)} malformed files, atomic failure and symlink protection passed"
    )


def check_interpolation(rng):
    # Check every 8-bit channel value, including 255 and intermediate cell boundaries.
    ramp = np.arange(256, dtype=np.uint8)
    rgb = np.stack((ramp, ramp[::-1], np.roll(ramp, 39)), axis=1)[None]
    for n in (2, 3, 16, 17, 33, 64, 65, 66):
        table = lut3d.grid(n)
        require(table.shape == (n, n, n, 3) and table.dtype == np.float32, "Grid format")
        np.testing.assert_array_equal(lut3d.apply(rgb, table), rgb)
        np.testing.assert_array_equal(lut3d.apply(rgb, table, 23), rgb)
    # A broadcast constant checks indexing at size 256 without a 192 MiB allocation.
    full = np.broadcast_to(np.float32([0.9, 0.7, 0.4]), (256, 256, 256, 3))
    require(
        np.max(np.abs(lut3d.apply(rgb, full) - np.array([230, 178, 102]))) <= 1,
        "Upper size boundary",
    )
    image = rng.integers(0, 256, (101, 129, 3), dtype=np.uint8)[:, ::-1, :]
    image[0, :4] = [[255, 255, 255], [0, 0, 0], [0, 255, 255], [3, 65, 128]]
    saved = image.copy()
    worst = 0
    count = 0
    for n, span in [(2, 1), (17, 1), (33, 1), (65, 1), (66, 1), (13, 5)]:
        table = rng.random((n, n, n, 3), dtype=np.float32) * span - (span - 1) / 2
        before = table.copy()
        for strength in [0, 17.5, 50, 100]:
            got = lut3d.apply(image, table, strength)
            want = reference(image, table, strength)
            require(got.dtype == np.uint8 and got.shape == image.shape, "Result format")
            diff = int(np.max(np.abs(got.astype(np.int16) - want)))
            require(diff <= int(strength != 0), f"Interpolation error {diff} for {n}³")
            worst = max(worst, diff)
            count += got.size
        np.testing.assert_array_equal(image, saved)
        np.testing.assert_array_equal(table, before)
    print(f"Float64 reference on {count:,} channel samples: max absolute error {worst}/255")


def benchmark(rng):
    pixels = rng.integers(0, 256, (2160, 3840, 3), dtype=np.uint8)
    t = lut3d.grid(33)[..., [2, 0, 1]]
    start = perf_counter()
    mapped = lut3d.apply(pixels, t)
    duration = perf_counter() - start
    for source, target in enumerate((1, 2, 0)):
        np.testing.assert_array_equal(pixels[..., source], mapped[..., target])
    print(f"3840×2160, 33³, exact striped rotation: {duration:.3f}s ({8.2944 / duration:.1f} MP/s)")
    large = lut3d.grid(66)[..., ::-1]
    sub = pixels[:128, :1024]
    np.testing.assert_array_equal(lut3d.apply(sub, large), sub[..., ::-1])
    print("66³ float fallback crossed a stripe boundary exactly")


def compare_ffmpeg(folder):
    """Optional independent consumer of a real exported table."""
    data = np.random.default_rng(42).integers(0, 256, (257, 91, 3), dtype=np.uint8)
    colors = lut3d.grid(33)
    table = np.sqrt(colors * 0.74 + colors[..., [1, 2, 0]] * 0.26)
    lut3d.save_cube(folder / "external.cube", table)
    command = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "91x257",
        "-i",
        "-",
        "-vf",
        "lut3d=file=external.cube:interp=trilinear",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    result = subprocess.run(
        command, input=data.tobytes(), stdout=subprocess.PIPE, cwd=folder, timeout=30, check=True
    )
    reference = np.frombuffer(result.stdout, dtype=np.uint8).reshape(data.shape)
    diff = np.abs(lut3d.apply(data, table).astype(np.int16) - reference)
    require(diff.max() <= 1, "FFmpeg comparison exceeded one code value")
    print(f"FFmpeg trilinear: {diff.size:,} channels, maximum error {diff.max()}/255")


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--temp-dir", type=Path, help="Parent for disposable test fixtures")
    options.add_argument(
        "--ffmpeg", action="store_true", help="Compare against FFmpeg's lut3d filter"
    )
    args = options.parse_args()
    rng = np.random.default_rng(202612)
    with tempfile.TemporaryDirectory(dir=args.temp_dir) as directory:
        check_cube(Path(directory), rng)
        check_input(Path(directory))
        if args.ffmpeg:
            compare_ffmpeg(Path(directory))
    check_interpolation(rng)
    benchmark(rng)
