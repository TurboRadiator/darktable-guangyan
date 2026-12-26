"""Display-referred looks. All 3D grids are encoded sRGB / D65, RGB axis order."""

from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
import numpy as np
import re
import hashlib
import json
import gy_log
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


# Original creative grades for developed sRGB pictures. Names give a style
# reference only. These are not measurements, camera firmware or vendor LUTs.
# Tone anchors are 8-bit notation for continuous curves, never pixel quantization.
class _Color(NamedTuple):
    name: str
    caption: str
    tone: tuple
    saturation: int
    shadows: tuple
    highlights: tuple
    # Hue center in degrees -> (angle shift, saturation points, luma lift)
    sectors: dict


class _Mono(NamedTuple):
    name: str
    caption: str
    tone: tuple
    mix: tuple


# fmt: off
_SERIES = {
    "哈苏 · H / X": {
        "h3d_ccd": _Color("H3D · CCD", "微暖的人像中间调，蓝天浓郁，绿叶偏橄榄。",
            (3, 25, 58, 135, 205, 233, 253), 107, (-3, 1, 4), (5, 1, -3),
            {5: (-3, 6, 2), 34: (-2, -3, 6), 115: (-11, -7, -3), 218: (7, 13, -8)}),
        "h4d_ccd": _Color("H4D · CCD", "深黑位配琥珀色高光，强化砖红与蓝绿的反差。",
            (1, 21, 53, 128, 207, 236, 254), 113, (-4, 1, 2), (6, 2, -5),
            {8: (-5, 9, -3), 53: (-5, 4, 3), 135: (11, -8, -4), 206: (4, 8, -10)}),
        "h5d_ccd": _Color("H5D · CCD", "肤色略带玫瑰色，暗部偏蓝紫，低饱和背景层次清楚。",
            (3, 28, 62, 138, 202, 229, 252), 103, (1, -1, 5), (4, -1, 1),
            {12: (-6, -4, 3), 42: (-3, -6, 5), 98: (12, -9, 0), 229: (5, 11, -6)}),
        "x1d": _Color("X1D · 柔光", "抬起暗部，青蓝清浅，适合柔和日光和浅色背景。",
            (7, 38, 76, 144, 201, 226, 249), 92, (-2, 1, 4), (2, 1, -2),
            {20: (1, 3, 3), 105: (-4, -5, 5), 215: (-8, 2, 8)}),
        "x2d": _Color("X2D · 自然", "保留中性色，轻提肤色亮度，让林木和湖面更通透。",
            (2, 31, 65, 134, 197, 226, 253), 101, (-1, 0, 1), (2, 1, 0),
            {18: (-2, -3, 6), 53: (2, -3, 1), 129: (5, 4, 3), 219: (-3, 4, -3)}),
    },
    "理光 · GR": {
        "gr_positive": _Color("GR · 正片", "压低暗部，红色鲜亮，天空沉蓝，适合日间街拍。",
            (2, 18, 49, 126, 208, 235, 254), 115, (-3, 2, 4), (5, 2, -5),
            {7: (-7, 12, 4), 57: (-7, -6, 1), 122: (12, -10, -5), 216: (9, 12, -12)}),
        "gr_negative": _Color("GR · 负片", "灰绿暗部和奶油色高光，减淡饱和的红与蓝。",
            (13, 35, 66, 138, 203, 227, 247), 88, (-4, 4, 1), (5, 2, -6),
            {0: (4, -6, 3), 54: (-8, 4, 3), 120: (-14, -4, -2), 220: (-9, -8, 5)}),
        "gr_bleach": _Color("GR · 漂白", "冷灰阴影，压低色彩并增强明暗对比，适合金属和建筑。",
            (3, 15, 44, 125, 213, 240, 253), 49, (-5, 0, 5), (4, 1, -3),
            {18: (-3, 4, -3), 105: (8, -8, -6), 218: (-8, -7, -9)}),
        "gr_cross": _Color("GR · 正冲负", "青绿阴影对比橙黄高光，适合霓虹和逆光。",
            (7, 20, 54, 136, 210, 235, 251), 108, (-10, 7, 5), (9, 4, -10),
            {8: (-10, 6, 0), 70: (11, 6, 4), 148: (15, 9, -5), 232: (-16, -10, -7)}),
        "gr_high_bw": _Mono("GR · 高反差黑白", "深邃的暗部、明亮的高光和陡峭的中间调。",
            (1, 9, 31, 118, 222, 245, 254), (35, 55, 10)),
    },
    "富士 · 数码": {
        "fuji_provia": _Color("PROVIA · 标准", "轻微提亮，蓝绿清晰，适合旅行和日常记录。",
            (2, 29, 61, 133, 201, 231, 254), 108, (-1, 0, 2), (2, 1, -2),
            {16: (-2, 1, 3), 102: (8, 3, 2), 226: (-4, 5, -4)}),
        "fuji_velvia": _Color("Velvia · 鲜艳", "饱和的红、绿和海蓝，压暗天空与山谷层次。",
            (2, 18, 47, 126, 209, 237, 254), 123, (0, -2, 5), (3, 0, -2),
            {0: (-4, 11, 3), 48: (2, 6, 3), 99: (10, 13, -4), 215: (7, 13, -10)}),
        "fuji_astia": _Color("ASTIA · 柔和", "浅暖肤色与淡蓝暗部，红粉色有光泽。",
            (6, 34, 69, 143, 206, 232, 252), 98, (-1, 0, 3), (4, 0, -1),
            {12: (-7, 6, 4), 41: (-3, -4, 5), 105: (5, -9, 3), 225: (-6, 6, 2)}),
        "fuji_classic_chrome": _Color("Classic Chrome", "低饱和、略暖的浅色和冷灰暗部，蓝色更深。",
            (5, 25, 55, 126, 197, 225, 248), 81, (-5, 2, 5), (4, 1, -4),
            {4: (3, -3, -3), 58: (-7, -5, 0), 105: (16, -9, -5), 220: (-12, 9, -10)}),
        "fuji_classic_neg": _Color("Classic Neg.", "青绿暗部、偏红的亮部，黄绿和红橙分离明显。",
            (9, 22, 48, 132, 212, 236, 250), 91, (-8, 4, 3), (7, -1, -2),
            {7: (-9, 9, 0), 55: (-5, -7, 3), 110: (20, 7, -6), 222: (-13, -5, -6)}),
        "fuji_eterna": _Color("ETERNA · 电影", "温和反差，青蓝阴影和偏暖亮部，保留低饱和细节。",
            (14, 39, 68, 128, 186, 212, 241), 76, (-5, 2, 6), (4, 2, -3),
            {20: (-2, 6, 4), 112: (8, -6, -4), 215: (-10, -2, 1)}),
        "fuji_acros_r": _Mono("ACROS · 红滤镜", "提亮肤色与红色，蓝天和深蓝织物变暗。",
            (3, 22, 52, 127, 207, 235, 253), (57, 37, 6)),
    },
    "柯达 · 彩色": {
        "kodak_gold_200": _Color("Gold 200", "暖黄色高光，饱满的红色与柔和的绿叶。",
            (8, 32, 65, 141, 206, 231, 251), 106, (0, 3, 1), (8, 4, -9),
            {2: (-1, 7, 2), 47: (-7, 12, 4), 112: (-16, -7, -3), 219: (-5, -6, 2)}),
        "kodak_portra_160": _Color("Portra 160", "柔亮的肤色，轻淡的米黄高光和低反差暗部。",
            (8, 39, 75, 141, 202, 227, 248), 90, (-1, 2, 2), (4, 2, -3),
            {10: (4, -3, 3), 40: (-4, -1, 7), 112: (9, -7, 8), 218: (-7, -1, 5)}),
        "kodak_portra_400": _Color("Portra 400", "蜜桃肤色，冷绿色阴影，中间调轻快。",
            (10, 36, 68, 140, 205, 231, 250), 96, (-3, 3, 2), (6, 2, -4),
            {12: (-5, 1, 4), 39: (-4, -2, 5), 110: (14, -9, 2), 218: (-9, 3, 2)}),
        "kodak_portra_800": _Color("Portra 800", "暖橙灯光和青蓝阴影，保留暗处的彩色层次。",
            (8, 26, 55, 133, 202, 230, 249), 104, (-5, 1, 6), (8, 2, -6),
            {4: (-4, 3, -1), 45: (-7, 7, 5), 108: (11, -10, -6), 228: (-10, 5, -5)}),
        "kodak_ektar_100": _Color("Ektar 100", "饱满的朱红与湛蓝，适合高彩度风景和静物。",
            (3, 22, 54, 133, 208, 236, 253), 118, (0, 0, 4), (5, 1, -4),
            {0: (3, 15, -3), 58: (-5, 8, 1), 112: (-11, 5, -5), 213: (9, 10, -6)}),
        "kodak_ultramax_400": _Color("UltraMax 400", "暖橙与偏青的蓝色对照，日光下颜色鲜明。",
            (6, 27, 62, 140, 209, 234, 252), 113, (-2, 1, 5), (7, 4, -6),
            {9: (-3, 4, 3), 46: (-8, 7, 3), 107: (-6, -4, 0), 220: (-9, 11, -4)}),
        "kodak_ektachrome_e100": _Color("Ektachrome E100", "清冷高光，亮蓝和青色鲜明，白色偏中性。",
            (1, 19, 51, 125, 208, 236, 254), 112, (-2, 0, 5), (0, 1, 2),
            {12: (-4, 5, 0), 122: (9, 4, -4), 191: (6, 9, 2), 238: (-9, 9, -3)}),
        "kodak_kodachrome_64": _Color("Kodachrome 64", "深色调、微暖高光，突出深红色和偏紫的蓝。",
            (2, 17, 44, 120, 203, 233, 251), 105, (1, 0, 3), (6, 3, -6),
            {0: (-5, 17, -3), 55: (-8, 3, 1), 120: (-12, -9, -8), 224: (9, 13, -8)}),
    },
    "富士 · 胶片": {
        "fuji_superia_400": _Color("Superia X-TRA 400", "微绿阴影和洋红高光，突出绿色与青蓝色。",
            (8, 27, 57, 135, 208, 233, 251), 105, (-4, 5, 1), (5, -1, 2),
            {2: (-8, 6, 0), 58: (6, -4, 3), 116: (12, 11, -2), 216: (-11, 4, 0)}),
        "fuji_pro_400h": _Color("Pro 400H", "薄荷绿与柔粉色，适合明亮的户外人像。",
            (12, 44, 81, 146, 205, 229, 248), 87, (-4, 4, 2), (3, 0, 1),
            {9: (-6, 4, 1), 43: (-5, -3, 6), 112: (19, 2, 10), 215: (-10, -6, 8)}),
        "fuji_c200": _Color("C200", "淡金阳光与青绿树影，适中的反差和饱和度。",
            (7, 31, 66, 136, 203, 229, 251), 99, (-4, 4, -1), (4, 3, -4),
            {14: (-3, 4, 5), 57: (6, 1, 2), 120: (8, 4, 3), 222: (-7, 4, 1)}),
        "fuji_velvia_50": _Color("Velvia 50", "浓郁的蓝紫色与鲜绿色，强反差反转片风格。",
            (1, 14, 40, 118, 211, 240, 254), 127, (1, -2, 5), (3, 0, -1),
            {1: (-7, 8, 0), 47: (-2, 8, 4), 102: (13, 15, -5), 221: (10, 16, -12)}),
        "fuji_provia_100f": _Color("Provia 100F", "偏冷的反转片，深蓝、青绿和彩色高光分离清晰。",
            (2, 20, 50, 124, 204, 232, 254), 115, (-2, 0, 6), (1, 1, 1),
            {6: (-3, 3, -2), 104: (12, 8, -5), 193: (-5, 4, 2), 224: (6, 8, -6)}),
    },
    "黑白胶片": {
        "ilford_hp5": _Mono("Ilford HP5 Plus", "宽松的灰阶与柔和阴影，保留衣物和云层细节。",
            (7, 33, 65, 130, 195, 223, 249), (30, 55, 15)),
        "ilford_delta": _Mono("Ilford Delta 100", "干净的高光与细密的中间调，强调草木明度。",
            (2, 25, 60, 135, 205, 232, 254), (23, 69, 8)),
        "kodak_tri_x": _Mono("Kodak Tri-X 400", "厚重黑位和硬朗的中间调，适合街头光影。",
            (4, 19, 47, 126, 212, 239, 251), (38, 49, 13)),
        "kodak_tmax": _Mono("Kodak T-Max 100", "明晰的层次，顺滑的亮部与中性明度。",
            (1, 26, 58, 129, 199, 230, 254), (26, 62, 12)),
    },
    "电影与其他": {
        "vision3_250d": _Color("VISION3 250D", "日光电影色调，柔金色肤色与灰青色阴影。",
            (10, 37, 69, 133, 193, 221, 247), 91, (-4, 3, 4), (5, 3, -5),
            {18: (-3, 5, 5), 55: (-9, 2, 1), 111: (8, -6, -6), 221: (-9, 1, -6)}),
        "vision3_500t": _Color("VISION3 500T", "压低中间调，分离青蓝暗处和橙红灯光。",
            (7, 24, 53, 120, 188, 219, 247), 97, (-7, 2, 9), (7, 1, -4),
            {15: (-4, 5, 3), 55: (-11, 4, 6), 120: (15, -10, -4), 219: (-15, 10, -4)}),
        "cinestill_800t": _Color("CineStill 800T", "明亮的青蓝与红色霓虹，压暗蓝紫背景。",
            (6, 21, 49, 126, 203, 234, 252), 111, (-8, 2, 12), (8, -2, 0),
            {6: (-7, 14, 6), 48: (-10, 4, 2), 115: (18, -6, -4), 220: (-16, 8, -6)}),
        "agfa_vista": _Color("Agfa Vista 200", "红橙织物与浅暖肤色，轻柔的灰蓝阴影。",
            (10, 34, 64, 137, 200, 226, 247), 102, (1, 0, 4), (6, 0, -5),
            {2: (2, 10, 2), 54: (-12, 1, 0), 119: (-9, -5, -1), 224: (3, -4, 0)}),
    },
}
# fmt: on
_RECIPES = {key: look for series in _SERIES.values() for key, look in series.items()}
NEW_KEYS = tuple(_RECIPES)


DATA = Path(__file__).resolve().parent / "color_data"


@lru_cache(maxsize=1)
def data_profiles():
    catalog = {}
    for folder, private in ((DATA, False), (LOCAL / "paired", True)):
        path = folder / "index.json"
        if private and not path.is_file():
            continue
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
            for key, row in rows.items():
                if not re.fullmatch(
                    r"(cam_[a-z0-9_]+)" if private else r"(film|sg|hncs)_[a-z0-9_]+", key
                ):
                    raise ValueError("无效的色表名称")
                if not all(
                    isinstance(row[k], str) for k in ("name", "group", "description", "sha256")
                ):
                    raise ValueError("无效的色表信息")
                catalog[key] = {**row, "folder": folder}
        except (OSError, KeyError, TypeError, ValueError, AttributeError) as err:
            gy_log.event("lut_index", "invalid", exc=err)
            if not private:
                raise ValueError("内置色表索引损坏，请重新解压光颜") from err
    return catalog


def _read_grid(key):
    item = data_profiles()[key]
    path = item["folder"] / (key + ".rgb16")
    if path.stat().st_size != 33**3 * 6:
        raise ValueError("色表尺寸错误")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("色表校验失败，请重新安装")
    return np.frombuffer(raw, dtype="<u2").reshape(33, 33, 33, 3).astype("f") / 65535


def description(key):
    """A short caption for the profile picker and the selected look."""
    if key in data_profiles():
        return data_profiles()[key]["description"]
    if key in _RECIPES:
        return "旧版创意配色 · " + _RECIPES[key].caption
    if key in LOCAL_NAMES:
        return "本机色表 · sRGB 65 阶"
    return "原创模拟 · sRGB 33 阶" if key in CAMERA or key in FILM else ""


def collections():
    groups = {}
    for key, item in data_profiles().items():
        groups.setdefault(item["group"], {})[key] = item["name"]
    camera, film = {}, {}
    for key, name in LOCAL_NAMES.items():
        if (LOCAL / (key + ".npy")).is_file():
            (film if key.startswith("film") else camera)[key] = name
    return {
        **groups,
        **{
            "创意 · " + name: {k: v.name for k, v in group.items()}
            for name, group in _SERIES.items()
        },
        "相机与扫描": {**camera, **CAMERA},
        "胶片模拟": {**film, **FILM},
    }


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


_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype="f")


def _tone(y, curve):
    """Monotonic cubic Hermite interpolation with harmonic mean slopes."""
    x = np.float32([0, 32, 64, 128, 192, 224, 255]) / 255
    v = np.asarray(curve, dtype="f") / 255
    slopes = np.diff(v) / np.diff(x)
    tangent = np.r_[slopes[0], 2 / (1 / slopes[:-1] + 1 / slopes[1:]), slopes[-1]]
    i = np.clip(np.searchsorted(x, y) - 1, 0, len(slopes) - 1)
    step = x[i + 1] - x[i]
    t = (y - x[i]) / step
    smooth = t * t * (3 - 2 * t)
    bend = (1 - t) * tangent[i] - t * tangent[i + 1]
    return v[i] + smooth * (v[i + 1] - v[i]) + step * t * (1 - t) * bend


def _bake(rgb, look):
    """Evaluate the creative grade on lattice nodes only, never on a photo."""
    if isinstance(look, _Mono):
        # Weight channels before the tone curve, just as a color filter
        # changes exposure before a negative is developed.
        density = _tone(rgb @ (np.float32(look.mix) / 100), look.tone)
        return np.repeat(density[..., None], 3, axis=-1)

    luma = rgb @ _LUMA
    red, green, blue = np.moveaxis(rgb, -1, 0)
    # Opponent plane with hue angles R=0, G=120, B=240. Cosine lobes cross
    # the red seam smoothly. Regularization fades corrections near neutral.
    u = (2 * red - green - blue) / 3
    v = (green - blue) / np.float32(np.sqrt(3))
    c2 = u * u + v * v
    radius = np.sqrt(c2 + 0.025**2)

    def sector(center):
        phi = np.deg2rad(np.float32(center))
        return np.maximum((u * np.cos(phi) + v * np.sin(phi)) / radius, 0) ** 8

    rotation, sat, lift = np.zeros((3,) + u.shape, dtype="f")
    for center, (angle, color, value) in look.sectors.items():
        w = sector(center)
        rotation += w * angle
        sat += w * color
        lift += w * value
    # Moderate changes to skin-like reds/oranges while leaving more saturated
    # subjects (brick, flowers) expressive. This is purely a function of RGB.
    guard = 1 - 0.64 * sector(26) / (1 + (c2 / 0.085) ** 2)
    angle = np.deg2rad(rotation * guard)
    gain = 1 + (look.saturation - 100 + sat) * guard / 100
    y = _tone(luma, look.tone)
    y += lift * guard * np.sqrt(c2) * y * (1 - y) * (8 / 255)
    y = y[..., None]
    cos, sin = gain * np.cos(angle), gain * np.sin(angle)
    a = u * cos - v * sin
    b = (u * sin + v * cos) * np.float32(np.sqrt(3) / 2)
    delta = np.stack((a, b - 0.5 * a, -b - 0.5 * a), axis=-1)

    # Desaturate near the toe and shoulder. Without this a steep tone
    # curve can bend the interpolated neutral ramp backwards in edge cells.
    delta *= 1 - 0.78 * ((1 - y) ** 18 + y**18) / (1 + c2[..., None] / 0.03)

    # Smooth shadow and highlight tints peak at 25% and 75% respectively.
    # Keep neutral endpoints and remove the luma component before gamut fitting.
    dark = np.float32(look.shadows)
    light = np.float32(look.highlights)
    tint = (1 - y) ** 2 * dark + y**2 * light
    delta += (9.48 / 255) * y * (1 - y) * tint * guard[..., None]
    delta -= (delta @ _LUMA)[..., None]

    # Fit the RGB span in gamut with one affine transform, preserving hue.
    # A smooth bound on overflow avoids a sharp seam where the dominant
    # channel switches (e.g. at saturated blues and yellows). Narrow the
    # shoulder near neutral black and white to retain the selected endpoints.
    color = y + delta
    width2 = (0.008 + 0.13 * radius[..., None]) ** 2

    def over(value):
        positive = 0.5 * (value + np.sqrt(value**2 + width2))
        return np.sqrt(np.sum(positive**2, axis=-1, keepdims=True))

    bottom = over(-color)
    top = over(color - 1)
    return (color + bottom) / (1 + bottom + top)


@lru_cache(maxsize=12)
def builtin(key):
    if key in data_profiles():
        return _read_grid(key)
    if key.startswith("cam_"):
        raise ValueError("缺少本机同拍色表，请重新选择模拟")
    if key in LOCAL_NAMES:
        path = LOCAL / (key + ".npy")
        if not path.is_file():
            raise ValueError(f"本机缺少配方 {LOCAL_NAMES[key]}，请重新选择")
        data = np.load(path, allow_pickle=False)
        if data.dtype != np.uint16 or data.shape != (65, 65, 65, 3):
            raise ValueError("本机色表格式无效")
        return data.astype("f") / 65535
    x = lut3d.grid(33)
    if key in _RECIPES:
        return _bake(x, _RECIPES[key])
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
    key = p.get("profile") or ""
    notes = []
    if not p.get("cube_path") and key in data_profiles():
        entry = data_profiles()[key]
        notes = [key + " | strength " + str(t * 100) + "%"]
        if key.startswith("hncs_"):
            notes.extend(
                [
                    "X2D II adapted from measurements (c) Thomas Hammoudi, CC BY 4.0",
                    "https://creativecommons.org/licenses/by/4.0/",
                    "Changed: sRGB gamut selection, fitted 3D lookup, strength blend.",
                ]
            )
        elif key.startswith("sg_"):
            notes.append("S. Guyader / FilmSim CC0-1.0, resampled from 8-bit HaldCLUT")
        elif key.startswith("film_"):
            notes.append(
                "Spectral Film LUT 0.20.1 (c) 2026 Jan Lohse, MIT. Simulated film process."
            )
        else:
            notes.append("Local camera pair fit for personal testing only.")
        notes.append(entry["source"])
    lut3d.save_cube(path, data, title="Guangyan sRGB D65", comments=notes)
