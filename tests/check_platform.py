"""Portable integration checks. Run with a private temporary directory as argument."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform in ("win32", "darwin"):
    from native.runtime import prepare_environment

    prepare_environment()
else:
    sys.path.insert(1, str(ROOT / "lib"))

import numpy as np
from PIL import Image
import gy_job, gy_log, install, profiles, rgbio, export_copy


def run(folder):
    config = folder / "config"
    config.mkdir()
    original = b"\xef\xbb\xbf-- existing\r\nreturn\r\n"
    luarc = config / "luarc"
    luarc.write_bytes(original)
    python = Path(sys.executable)
    install.configure(config, False, False, python)
    install.configure(config, False, True, python)
    assert install.lua_string(python) in luarc.read_text("utf8")
    install.configure(config, True, False)
    assert luarc.read_bytes() == original
    gy_log.setup(config)
    private = "private-name.jpeg"
    try:
        with gy_log.stage("models"):
            raise OSError("problem with " + private)
    except OSError:
        pass
    gy_log.event("editor", file=private, gps="GPS", format="C:/" + private)
    log = gy_log.logfile()
    assert log.is_file()
    for data in (log.read_text(), gy_log.report()):
        assert "failed" in data and "OSError" in data
        assert private not in data and "GPS" not in data and str(folder) not in data
    limit = gy_log.LIMIT
    gy_log.LIMIT = 1
    assert gy_log.event("test")
    gy_log.LIMIT = limit
    assert log.with_suffix(".log.1").exists()
    gy_log.setup(luarc)
    assert gy_log.event("test") == False
    gy_log.setup(config)
    # A user photograph is never part of a worker command.
    src = folder / "旅行 %f & München ' 01.jpg"
    exif = Image.Exif()
    exif[0x010F] = "Studio"
    exif[0x0110] = "Snapshot"
    Image.new("RGB", (250, 250), "gray").save(src, exif=exif)
    source = src.read_bytes()
    base = np.arange(65536, dtype=np.uint16).reshape(256, 256)
    frame = np.stack([base, base.T, 65535 - base], axis=-1)
    for fmt in ("png", "tiff"):
        path = export_copy.save_copy(frame, src, fmt=fmt, depth=16)
        actual, icc = rgbio.read_with_profile(path)
        assert np.array_equal(actual, frame) and icc == rgbio.SRGB
        assert export_copy._inspect(path)["IFD0:Model"] == "Snapshot"
    job = folder / "guangyan-01234567-12345678"
    gy_job.job("create", job)
    try:
        gy_job.job("create", job)
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing job reused")
    (job / "input.png").write_bytes(path.with_name(src.stem + "-光颜.png").read_bytes())
    (job / "config").write_bytes(os.fsencode(config))
    (job / "source").write_bytes(os.fsencode(src))
    settings = {"profile": "h3d_ccd", "_export": {"fmt": "png", "depth": 16, "metadata": True}}
    (job / "params.json").write_text(json.dumps(settings), encoding="utf-8")
    cmd = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(ROOT / "main.py"),
        str(job),
        "@source",
        "reuse",
        "1",
    ]
    proc = subprocess.run(cmd, timeout=140)
    if proc.returncode:
        raise RuntimeError(
            (job / "error").read_text(encoding="utf8")
            if (job / "error").exists()
            else "worker exited"
        )
    dest = Path(os.fsdecode((job / "result").read_bytes()))
    assert np.array_equal(rgbio.read(dest), profiles.apply(frame, settings))
    assert src.read_bytes() == source and "München" not in gy_log.report()
    assert "stage=detection" in gy_log.report() and "stage=save" in gy_log.report()
    for path in job.iterdir():
        path.unlink()
    gy_job.job("close", job)
    print(
        "Native launch settings, log redaction and rotation, RGB16 PNG/TIFF, EXIF, Unicode path and LUT worker passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=sys.argv[1] if len(sys.argv) > 1 else None) as temp:
        run(Path(temp))
