"""Reproduce the chart medians and audit independent RAW metadata (read-only)."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform not in ("win32", "darwin"):
    sys.path.insert(1, str(ROOT / "lib"))

# Keys are EXIF models. These three CC0 frames contain no chart.
# Locate by numeric ID in https://raw.pixls.us/json/getrepository.php
CONTROLS = {
    "NIKON Z 5": (
        "4136.NEF",
        6040,
        4032,
        "9870248c45532080c2459f3b52cdcc4a07bc8846ad50cbb81c7c1c6dc5e36d91",
    ),
    "ILCE-7RM5": (
        "6235.ARW",
        9568,
        6376,
        "92d962578abe59f686ae57016e87d5f81e03f17404bd1959aa9628bd5a52ca91",
    ),
    "ILCE-7R": (
        "846.ARW",
        7366,
        4920,
        "12240fdb6d03ef3fbfeae7898f374976ae2221418942fc28f0b2aa933ba058ba",
    ),
}

# Values in this dictionary locate vendor/model records, not transforms.
LIBRAW = {
    "NIKON Z 5": ("Nikon", "Z 5"),
    "ILCE-7RM5": ("Sony", "ILCE-7RM5"),
    "ILCE-7R": ("Sony", "ILCE-7R"),
    "Canon EOS 5D": ("Canon", "EOS 5D"),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_matrix(xml, cpp):
    """Match all RawSpeed modes, including the Z 5's 12 and 14 bit entries."""
    cameras = ET.parse(xml).findall(".//Camera")
    code = cpp.read_text(encoding="utf-8")
    for model, (maker, short_name) in LIBRAW.items():
        pattern = (
            r"LIBRAW_CAMERAMAKER_"
            + maker
            + r',\s*"'
            + re.escape(short_name)
            + r'"\s*,[^{}]+\{\s*([-0-9,\s]+)\}'
        )
        block = re.search(pattern, code)
        check(block, f"{model} missing from LibRaw")
        values = [int(n) for n in block[1].split(",")]
        modes = [c for c in cameras if c.get("model") == model]
        check(modes and len(values) == 9, f"{model} missing or invalid record")
        for camera in modes:
            rows = camera.findall("./ColorMatrices/ColorMatrix/ColorMatrixRow")
            ints = [int(n) for row in rows for n in row.text.split()]
            check(ints == values, f"{model} matrix mismatch")
            sensor = camera.find("Sensor")
            print(model, camera.get("mode", "default"), sensor.attrib, ints)


def audit_sources(folder):
    """Inspect the upstream model sources separately. Never apply them to sRGB."""
    sources = {
        "NIKON Z 5.dcp": "9f9cbe66270704d5c811ee7e13bf2003a549a8521ff8a744f700d18b62c94d3a",
        "Canon EOS 5D.dcp": "bc874fc6d16d393487f4732e88bdabe0f1b9b808e20cd0d0055905613d4234f1",
        "ilce-7rm5-lightcraft.json": "455861b461eef57961bef49ed6c6045714f8c7f1f5954dd03c2de1c35012a95a",
    }
    for name, checksum in sources.items():
        path = (folder / name).resolve()
        check(digest(path) == checksum, f"{name} source checksum mismatch")
        if path.suffix == ".dcp":
            fields = (
                "UniqueCameraModel",
                "CalibrationIlluminant1",
                "CalibrationIlluminant2",
                "ProfileCopyright",
                "ProfileHueSatMapDims",
                "ProfileToneCurve",
                "ColorMatrix1",
                "ColorMatrix2",
                "ForwardMatrix1",
                "ForwardMatrix2",
            )
            result = subprocess.check_output(
                ["exiftool", "-j", *("-" + k for k in fields), str(path)], timeout=15
            )
            data = json.loads(result)[0]
            check(data["UniqueCameraModel"] == path.stem, f"{name} model mismatch")
            print({k: data[k] for k in fields if k in data})
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
            check(data["model"] == "ILCE-7RM5", f"{name} model mismatch")
            print({k: data[k] for k in ("model", "files", "samples", "matrix")})


def read_frame(folder, name, model, width, height, checksum):
    import cv2
    from PIL import Image, ImageCms
    from io import BytesIO

    check(digest(folder / name) == checksum, f"{name} RAW checksum mismatch")
    path = folder / (name + ".png")
    with Image.open(path) as im:
        check(im.size == (width, height), f"{name} dimension mismatch")
        profile = ImageCms.getOpenProfile(BytesIO(im.info["icc_profile"]))
        check("srgb" in ImageCms.getProfileDescription(profile).lower(), f"{name} ICC mismatch")
        check(im.getexif().get(272, "").strip() == model, f"{name} EXIF model mismatch")
    frame = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    check(
        frame is not None and frame.dtype.name == "uint16" and frame.shape == (height, width, 3),
        f"{name} requires 16-bit RGB PNG",
    )
    return frame[:, :, ::-1]


def check_holdout():
    """Report one out-of-condition result through the actual 16-bit path."""
    import calibration
    import chart
    import numpy as np
    import tempfile

    row = json.loads((HERE / "a7ii-a.json").read_text(encoding="utf-8"))
    sample = np.rint(row["rgb16"][:18]).astype("uint16")[None]
    target = np.asarray(chart.LAB["2000"][:18])
    with tempfile.TemporaryDirectory() as isolated:
        fit, _ = calibration.resolve("SONY / ILCE-7M2", Path(isolated))
    check(fit, "daylight profile unavailable")
    for mode in ("off", "chroma", "chart"):
        rgb = calibration.apply(sample, fit, mode)[0].astype(float) / 65535
        delta = chart.de00(chart.lab(rgb), target)
        print(f"ILCE-7M2 daylight to tungsten holdout, {mode}, mean DE00 {delta.mean():.2f}")


def check_routing(folder, name, frame, expected, record=None):
    """Check the real EXIF path and sample 1/144 of the pixels, with no user files."""
    import calibration
    import numpy as np
    import tempfile

    camera = calibration.identify(folder / name)
    check(camera == expected, f"{name} unexpected camera {camera}")
    check(not calibration.identify(folder / (name + ".png")), f"{name} PNG matched as RAW")
    with tempfile.TemporaryDirectory() as isolated:
        fit, _ = calibration.resolve(camera, Path(isolated))
    check(bool(fit) == bool(record), f"{name} unexpected calibration status")
    pixels = frame[::12, ::12].copy()
    for mode in ("off", "chroma", "chart"):
        result = calibration.apply(pixels, fit, mode)
        changed = not np.array_equal(result, pixels)
        check(changed == bool(record and mode != "off"), f"{name} unexpected {mode} effect")
    print(camera, "chart active" if fit else "no extra transform")


# The tungsten shot is excluded from fitting, but the same model still selects
# its daylight-derived profile when explicitly enabled. Check routing separately.
ROUTING = {
    "5d": ("CANON / EOS 5D", "5d.json"),
    "a7ii-d65": ("SONY / ILCE-7M2", "a7ii-d65.json"),
    "a7ii-a": ("SONY / ILCE-7M2", "a7ii-d65.json"),
    "coolpix-a": ("NIKON / COOLPIX A", "coolpix-a.json"),
    "k3ii": ("RICOH IMAGING COMPANY, LTD. / PENTAX K-3 II", "k3ii.json"),
    "em1ii": ("OLYMPUS CORPORATION / E-M1MARKII", None),
    "d2h": ("NIKON / NIKON D2H", None),
}


def verify_chart(path, folder=None, routing=False):
    import numpy as np
    from chart import centers

    row = json.loads(path.read_text(encoding="utf-8"))
    data = np.array(row["rgb16"])
    check(
        data.shape == (24, 3) and np.array_equal(data / 65535, row["rgb"]),
        f"{path.stem} normalization",
    )
    pts = np.rint(centers(row["corners"])).astype(int)
    check(len(row["samples"]) == len(pts) == 24, "24 patches required")
    name = str(row["raw_id"]) + Path(row["url"]).suffix
    frame = None
    if folder is not None:
        frame = read_frame(
            folder, name, row["model"], row["width"], row["height"], row["raw_sha256"]
        )
    if routing:
        check_routing(folder, name, frame, *ROUTING[path.stem])
    radius = row["window_size"] // 2
    for i, ((x, y), sample) in enumerate(zip(pts, row["samples"])):
        check((x, y) == (sample["x"], sample["y"]), f"{name} patch {i + 1} center mismatch")
        check(np.array_equal(sample["q50"], data[i]), f"{name} patch {i + 1} median mismatch")
        if frame is None:
            continue
        pixels = frame[y - radius : y + radius, x - radius : x + radius].reshape(-1, 3)
        check(len(pixels) == (2 * radius) ** 2, f"{name} patch outside frame")
        ref = [sample[key] for key in ("q05", "q50", "q95")]
        actual = np.percentile(pixels, [5, 50, 95], axis=0)
        check(
            np.allclose(actual, ref, rtol=0, atol=1e-6), f"{name} patch {i + 1} quantile mismatch"
        )
        clip = np.mean((pixels == 65535) | (pixels == 0))
        check(abs(clip - sample["clip"]) < 1e-10, f"{name} patch {i + 1} clipping mismatch")
    print(path.stem, row["model"], "24 patches", "re-measured" if folder else "record checked")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrices", nargs=2, type=Path, metavar=("CAMERAS_XML", "COLORDATA_CPP"))
    parser.add_argument("--sources", type=Path, help="directory with DCP and LightCraft metadata")
    parser.add_argument("--frames", type=Path, help="directory with <ID>.<ext> and <ID>.<ext>.png")
    parser.add_argument("--holdout", action="store_true", help="evaluate the tungsten holdout")
    parser.add_argument(
        "--routing", action="store_true", help="check the plugin on real EXIF inputs"
    )
    parser.add_argument(
        "--controls", action="store_true", help="also read the three non-chart controls"
    )
    parser.add_argument(
        "charts", nargs="*", help="one or more record IDs, e.g. 5d. Defaults to all."
    )
    args = parser.parse_args()
    if args.holdout:
        check_holdout()
    if args.matrices:
        audit_matrix(*args.matrices)
    if args.sources:
        audit_sources(args.sources)
    if (args.controls or args.routing) and not args.frames:
        parser.error("--controls and --routing require --frames")
    if args.controls:
        for model, (name, width, height, checksum) in CONTROLS.items():
            frame = read_frame(args.frames, name, model, width, height, checksum)
            if args.routing:
                key = "NIKON / Z 5" if model == "NIKON Z 5" else "SONY / " + model
                check_routing(args.frames, name, frame, key)
            del frame
            print(model, name, "control verified")
    records = {key: HERE / (key + ".json") for key in ROUTING}
    public = json.loads((ROOT / "color_data" / "charts.json").read_text(encoding="utf-8"))
    for camera, source in ROUTING.values():
        if source:
            measured = json.loads((HERE / source).read_text(encoding="utf-8"))
            check(
                public[camera]["source"] == source and public[camera]["rgb"] == measured["rgb"],
                f"{camera} published record mismatch",
            )
    for key in args.charts or sorted(records):
        if key not in records:
            parser.error(f"unknown record {key}")
        verify_chart(records[key], args.frames, args.routing)


if __name__ == "__main__":
    main()
