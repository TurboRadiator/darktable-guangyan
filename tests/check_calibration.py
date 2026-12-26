"""Public chart fixtures only. No raw photos, graphical session or network needed."""

from pathlib import Path
import sys
import json
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform not in ("darwin", "win32"):
    sys.path.insert(1, str(ROOT / "lib"))
else:
    from native.runtime import prepare_environment

    prepare_environment()
import numpy as np
import engine
import chart
import calibration as cal
import profiles
from vision import Analysis


def check(folder):
    assert abs(chart.de00([50, 2.6772, -79.7751], [50, 0, -82.7485]) - 2.0425) < 0.00005
    assert abs(chart.de00([50, 0, 0], [50, -1, 2]) - 2.3669) < 0.00005
    rng = np.random.default_rng(202612)
    pixels = rng.random((64, 64, 3))
    assert np.abs(chart.rgb(chart.lab(pixels)) - pixels).max() < 1e-8
    for m in ["Canon EOS 5D Mark II", "Canon EOS 5DS", "Canon EOS 5D Mark IV"]:
        assert not cal.resolve(cal.camera_id("Canon", m), folder)[0]
    assert cal.camera_id("Nikon Corporation", "NIKON Z 5") == "NIKON / Z 5"
    assert cal.camera_id("SONY", "ILCE-7RM5") != cal.camera_id("SONY", "ILCE-7M5")
    assert cal.camera_id("SONY", "ILCE-7RM5") != cal.camera_id("SONY", "ILCE-7R")
    assert not cal.identify(folder / "old.tiff")
    with patch("export_copy._exif", side_effect=RuntimeError("no exiftool")):
        assert not cal.identify(folder / "foo.arw")
    with patch(
        "export_copy._exif",
        return_value='[{"FileType":"JPEG","Make":"Canon","Model":"Canon EOS 5D"}]',
    ):
        assert not cal.identify(folder / "fake.cr2")
    records = json.loads((ROOT / "color_data/charts.json").read_text(encoding="utf-8"))
    ramp = np.repeat(np.arange(65536, dtype="u2").reshape(256, 256, 1), 3, axis=-1)
    frame = (pixels * 65535).astype("u2")
    empty = Analysis([], [], np.zeros(frame.shape[:2], "u1"))
    for name, row in records.items():
        fit, origin = cal.resolve(name, folder)
        material = json.loads(
            (ROOT / "tools" / "inputdata" / row["source"]).read_text(encoding="utf-8")
        )
        assert row["rgb"] == material["rgb"] and origin.startswith("公开")
        assert cal.apply(frame, fit, "off") is frame
        for mode in ("chroma", "chart"):
            assert fit[mode]["after"] < fit["before"]
            v = cal.apply(ramp, fit, mode)
            assert np.ptp(v, axis=-1).max() <= 1
            assert np.diff(v.reshape(-1, 3).astype(int), axis=0).min() >= 0
            if mode == "chroma":
                assert np.array_equal(v, ramp)
            p = {"profile": "film_kodak_portra_400", "input_mode": mode}
            expected = profiles.apply(cal.apply(frame, fit, mode), p)
            actual = engine.render(frame, empty, dict(p, _input_fit=fit))
            assert np.array_equal(actual, expected)
            assert np.array_equal(engine.render(frame, empty, p), profiles.apply(frame, p))
            assert not np.array_equal(expected, profiles.apply(frame, p))
    fixture = records["CANON / EOS 5D"]
    rgb = np.rint(np.array(fixture["rgb"]) * 65535).astype("u2")
    board = rgb.reshape(4, 6, 3).repeat(40, 0).repeat(40, 1)
    corners = np.array([(20, 20), (220, 20), (220, 140), (20, 140)]) / [240, 160]
    for _ in range(4):
        assert np.array_equal(np.rint(chart.sample(board, corners) * 65535), rgb)
        board = np.rot90(board)
        corners = np.stack([corners[:, 1], 1 - corners[:, 0]], -1)
    invalid = [np.zeros((24, 3)), np.full((24, 3), float("nan")), np.array(fixture["rgb"])[::-1]]
    for key in ("a7ii-a", "d2h", "em1ii"):
        invalid.append(
            json.loads((ROOT / "tools/inputdata" / (key + ".json")).read_text(encoding="utf-8"))[
                "rgb"
            ]
        )
    for bad in invalid:
        try:
            chart.fit(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid chart accepted")
    custom = "TEST / MOCK"
    path = cal.profile_path(folder, custom)
    engine.write_json(path, dict(fixture, camera=custom))
    assert cal.resolve(custom, folder)[0]
    assert not cal.resolve("TEST / MOCK II", folder)[0]
    path.write_text("invalid", encoding="utf-8")
    cal._load.cache_clear()
    assert not cal.resolve(custom, folder)[0]
    for key, item in profiles.data_profiles().items():
        grid = profiles.builtin(key)
        assert grid.shape == (33, 33, 33, 3) and np.isfinite(grid).all()
        assert 0 <= grid.min() < grid.max() <= 1
    print(
        "Validated input calibration, chart rotation, model matching, rejection, gray axis and render ordering."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
