"""Display-referred looks. All 3D grids are encoded sRGB / D65, RGB axis order."""

from functools import lru_cache
from pathlib import Path
import numpy as np
import lut3d

LOCAL = Path(__file__).resolve().parent / "local_profiles"
# Local research outputs are optional. Never silently substitute a different
# transform when a saved recipe references an unavailable table.
LOCAL_NAMES = {
    "imacon": "Imacon · 中间调 +15",
    "hasselblad": "H3D-39 · Standard",
    "film0": "直线负片 · +15",
    "film1": "Optima II 400",
    "film2": "Portra 160 NC",
    "film3": "Portra 160 VC",
    "film4": "VPS III 160",
}
CAMERA = {
    "scan": "扫描 · 明中调",
    "ccd": "CCD · 蓝调",
    "medium": "中画幅 · 柔光",
    "chrome": "风光 · 鲜明",
}
FILM = {
    "sun": "日光 200",
    "pastel": "柔彩 400",
    "night": "钨丝灯 800",
    "slide": "反转片 100",
    "silver": "银盐 320",
    "sepia": "暖棕 50",
}


def collections():
    camera, film = {}, {}
    for key, name in LOCAL_NAMES.items():
        if (LOCAL / (key + ".npy")).is_file():
            (film if key.startswith("film") else camera)[key] = name
    return {"相机与扫描": {**camera, **CAMERA}, "胶片模拟": {**film, **FILM}}


# Original aesthetic designs. Values describe a five-point tone curve, a
# colour matrix, then shadow/highlight biases in the encoded display space.
_DESIGNS = {
    "ccd": (
        (1, 53, 126, 201, 255),
        ((1.05, -0.04, -0.01), (-0.03, 1.03, 0), (0, -0.10, 1.10)),
        (-3, 3, 10),
        (1, 0, 3),
    ),
    "medium": (
        (4, 65, 139, 199, 250),
        ((0.94, 0.05, 0.01), (0.02, 0.97, 0.01), (0.02, 0.04, 0.94)),
        (1, 3, 5),
        (4, 1, -3),
    ),
    "chrome": (
        (0, 49, 126, 205, 255),
        ((1.10, -0.04, -0.06), (-0.04, 1.12, -0.08), (-0.06, -0.06, 1.12)),
        (0, 2, 4),
        (0, 2, -1),
    ),
    "sun": (
        (7, 63, 135, 205, 251),
        ((1.05, 0.01, -0.06), (0.02, 1, -0.02), (0.04, -0.02, 0.98)),
        (0, 4, 1),
        (10, 4, -10),
    ),
    "pastel": (
        (13, 74, 144, 208, 247),
        ((0.95, 0.04, 0.01), (0.08, 0.84, 0.08), (0.06, 0.04, 0.9)),
        (6, 2, 8),
        (6, 3, 0),
    ),
    "night": (
        (4, 46, 118, 189, 252),
        ((1.17, -0.08, -0.09), (0.02, 0.95, 0.03), (-0.07, 0.06, 1.01)),
        (-4, 9, 17),
        (12, 0, -8),
    ),
    "slide": (
        (0, 40, 116, 199, 255),
        ((1.12, -0.13, 0.01), (-0.07, 1.14, -0.07), (-0.02, -0.18, 1.20)),
        (2, 0, 6),
        (0, 0, 2),
    ),
    "silver": ((5, 50, 124, 208, 251), ((0.31, 0.56, 0.13),) * 3, (0, 0, 0), (0, 0, 0)),
    "sepia": ((10, 63, 124, 185, 241), ((0.37, 0.56, 0.07),) * 3, (11, 6, 2), (12, 2, -18)),
}


@lru_cache(maxsize=12)
def builtin(key):
    if key in LOCAL_NAMES:
        path = LOCAL / (key + ".npy")
        if not path.is_file():
            raise ValueError(f"本机缺少配方 {LOCAL_NAMES[key]}，请重新选择")
        data = np.load(path, allow_pickle=False)
        if data.dtype != np.uint16 or data.shape != (65, 65, 65, 3):
            raise ValueError("本机色表格式无效")
        return data.astype("f") / 65535
    x = lut3d.grid(33)
    if key == "scan":
        # Independent midtone lift, followed by a six-hue saturation push.
        x = x**0.84
        return np.maximum(x - 0.15 * (x.max(axis=-1, keepdims=True) - x), 0)
    if key not in _DESIGNS:
        raise ValueError("请重新选择模拟效果")
    curve, matrix, dark, light = _DESIGNS[key]
    rgb = x @ np.array(matrix, dtype="f").T
    rgb = np.interp(rgb, np.linspace(0, 1, 5), curve)
    y = (rgb @ np.float32([0.2126, 0.7152, 0.0722]))[..., None] / 255
    rgb += (1 - y) ** 2 * dark + y**2 * light
    return np.clip(rgb / 255, 0, 1).astype("f")


@lru_cache(maxsize=2)
def _load(path, mtime_ns, size):
    return lut3d.load_cube(path)


def table(p):
    if p.get("cube_path"):
        path = Path(p["cube_path"])
        stat = path.stat()
        return _load(str(path), stat.st_mtime_ns, stat.st_size)
    if p.get("profile"):
        return builtin(p["profile"])
    return None


def apply(rgb, p):
    strength = p.get("lut_strength", 100)
    if not strength:
        return rgb
    lut = table(p)
    return rgb if lut is None else lut3d.apply(rgb, lut, strength)


def export(path, p):
    data = table(p)
    if data is None:
        raise ValueError("请先选择模拟效果或导入色表")
    # Only the selected pointwise transform can be represented in a 3D LUT.
    t = p.get("lut_strength", 100) / 100
    if t != 1:
        data = data * t + lut3d.grid(len(data)) * (1 - t)
    lut3d.save_cube(path, data, title="Guangyan sRGB D65")
