"""Opt-in post-development calibration. Resolve the actual source for each batch item."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path

import numpy as np
import chart
import gy_log
import lut3d

ROOT = Path(__file__).resolve().parent
RAW_EXT = set("arw nef nrw crw cr2 cr3 dng orf raf pef rw2 rwl srw raw 3fr fff iiq mrw sr2".split())
# No substring or family matching. Keep Mark II, Z5II, A7 V and A7R V separate.
ALIASES = {
    ("CANON", "CANON EOS 5D"): "EOS 5D",
    ("NIKON", "NIKON Z 5"): "Z 5",
    ("NIKON", "NIKON Z5"): "Z 5",
    ("SONY", "A7R V"): "ILCE-7RM5",
    ("SONY", "A7RV"): "ILCE-7RM5",
    ("SONY", "A7R5"): "ILCE-7RM5",
}
MODES = {"off": "关闭额外校正", "chroma": "按机型校色 · 仅色度", "chart": "按机型校色 · 含灰阶"}


def camera_id(make, model):
    def clean(text):
        return " ".join(str(text or "").upper().split())[:100]

    make, model = clean(make), clean(model)
    if make == "NIKON CORPORATION":
        make = "NIKON"
    if not make or not model:
        return ""
    return make + " / " + ALIASES.get((make, model), model)


def identify(source):
    """Do not match rendered JPEG/TIFF copies by their inherited EXIF tags."""
    ext = source.suffix.lower().lstrip(".")
    if ext not in RAW_EXT:
        return ""
    from export_copy import _exif

    try:
        row = json.loads(
            _exif(["-j", "-FileType", "-IFD0:Make", "-IFD0:Model", str(source.absolute())])
        )[0]
        if str(row.get("FileType", "")).lower() not in RAW_EXT:
            return ""
        return camera_id(row.get("Make"), row.get("Model"))
    except (OSError, RuntimeError, ValueError, IndexError, TypeError, AttributeError) as exc:
        gy_log.event("input_camera", "unavailable", exc=exc)
        return ""


def profile_path(folder, camera):
    token = hashlib.sha256(camera.encode("utf-8")).hexdigest()
    return Path(folder) / "guangyan-calibration" / (token + ".json")


@lru_cache(maxsize=32)
def _load(camera, path, stamp):
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["camera"] != camera:
        raise ValueError("标定与相机不匹配")
    return chart.fit(data["rgb"], data["version"])


def resolve(camera, folder):
    if not camera:
        return None, "无可识别的 RAW 机型，保持原色"
    path = profile_path(folder, camera)
    try:
        if path.is_file():
            return _load(camera, path, path.stat().st_mtime_ns), "我的色卡"
        records = json.loads((ROOT / "color_data" / "charts.json").read_text(encoding="utf-8"))
        if camera in records:
            item = records[camera]
            return chart.fit(item["rgb"], item["version"]), "公开色卡 · 实验"
    except (OSError, ValueError, KeyError, TypeError, np.linalg.LinAlgError) as exc:
        gy_log.event("input_profile", "invalid", exc=exc)
        return None, "标定文件无效，保持原色"
    return None, "无匹配色卡，仅使用 darktable 显影结果"


def allowed(fit, mode):
    return bool(fit and mode in ("chart", "chroma") and fit[mode]["after"] < fit["before"])


def table(fit, mode):
    if not allowed(fit, mode):
        return None
    tone = tuple(map(tuple, fit["tone"])) if mode == "chart" else None
    return chart.bake(tuple(map(tuple, fit["matrix"])), tone)


def apply(image, fit, mode):
    data = table(fit, mode)
    return image if data is None else lut3d.apply(image, data)
