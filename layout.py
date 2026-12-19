"""光颜 — subject backgrounds, colour references, framing and overlays.

Inputs and outputs are uint8 RGB arrays. Only small colour statistics are
retained from the reference, so a saved grade does not embed the photograph.
"""

import math
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image, ImageOps, ImageFont, ImageDraw


_CHOICES_COLORS = ["白色", "黑色", "米白", "暖棕", "珊瑚", "海蓝", "薄荷", "金色"]
_COLORS = [
    (255, 255, 255),
    (15, 16, 19),
    (249, 244, 227),
    (96, 66, 50),
    (255, 111, 100),
    (42, 94, 152),
    (156, 237, 199),
    (238, 202, 119),
]
_SIZES = [
    None,
    (1, 1),
    (4, 5),
    (3, 4),
    (2, 3),
    (16, 9),
    (9, 16),
    (295, 413),
    (413, 579),
    (5, 4),
    (4, 3),
    (3, 2),
    (21, 9),
]
CHOICES = {
    "构图与边框": {
        "crop": [
            "裁剪 · 原比例",
            "1:1",
            "4:5",
            "3:4",
            "2:3",
            "16:9",
            "9:16",
            "一寸 · 295 × 413",
            "二寸 · 413 × 579",
            "5:4",
            "4:3",
            "3:2",
            "21:9",
        ],
        "rotation": ["旋转 · 0°", "顺时针 90°", "180°", "逆时针 90°"],
        "mirror": ["翻转 · 关", "左右镜像", "上下翻转"],
        "frame_color": ["边框 · " + c for c in _CHOICES_COLORS] + ["边框 · 均色"],
    },
    "换背景与追色": {
        "backdrop": [
            "背景 · 原图",
            "背景 · 白色",
            "背景 · 蓝色",
            "背景 · 红色",
            "背景 · 浅灰",
            "背景 · 自选图片",
        ],
    },
    "文字与贴纸": {
        "font_color": ["文字 · " + c for c in _CHOICES_COLORS],
        "font_style": ["文字 · 阴影", "文字 · 描边", "文字 · 纯色", "文字 · 底牌"],
        "sticker_layer": ["贴纸在文字下", "贴纸在文字上"],
    },
}
GROUPS = {
    "构图与边框": [
        ("straighten_angle", "校平角度", -30, 30, 0),
        ("crop_zoom", "放大裁剪", 0, 100, 0),
        ("crop_x", "选区左右", -100, 100, 0),
        ("crop_y", "选区上下", -100, 100, 0),
        ("frame", "边框宽度", 0, 100, 0),
        ("polaroid", "底边加宽", 0, 100, 0),
    ],
    "换背景与追色": [
        ("matte_edge", "边缘收缩 / 扩展", -100, 100, 0),
        ("matte_soft", "边缘柔化", 0, 100, 0),
        ("palette_mix", "追色微调 · 默认 60%", -60, 40, 0),
    ],
    "文字与贴纸": [
        ("caption_x", "文字左右", -100, 100, 0),
        ("caption_y", "文字上下", -100, 100, 0),
        ("font_size", "字号微调", -90, 100, 0),
        ("caption_angle", "文字旋转", -180, 180, 0),
        ("caption_fade", "文字淡化", 0, 100, 0),
        ("sticker_x", "贴纸左右", -100, 100, 0),
        ("sticker_y", "贴纸上下", -100, 100, 0),
        ("sticker_size", "贴纸缩放", -95, 100, 0),
        ("sticker_angle", "贴纸旋转", -180, 180, 0),
        ("sticker_fade", "贴纸淡化", 0, 100, 0),
    ],
}
PART_KEYS = ("backdrop",)


def _rows(frame):
    h, w = frame.shape[:2]
    stride = max(1, 420000 // w)
    for i in range(0, h, stride):
        yield slice(i, min(i + stride, h))


def _n(p, key, lo=-100, hi=100):
    return min(hi, max(lo, float(p.get(key, 0))))


def _choice(p, group, key):
    value = int(p.get(key, 0))
    return value if 0 <= value < len(CHOICES[group][key]) else 0


def palette(rgb):
    """JSON-ready compact Lab means, standard deviations and tone quantiles."""
    h, w = rgb.shape[:2]
    ratio = min(1.0, 600 / max(h, w))
    thumb = cv.resize(
        rgb, (max(1, round(w * ratio)), max(1, round(h * ratio))), interpolation=cv.INTER_AREA
    )
    lab = cv.cvtColor(thumb, cv.COLOR_RGB2LAB)
    mean, std = cv.meanStdDev(lab)
    levels = np.percentile(lab[:, :, 0], [1, 10, 25, 50, 75, 90, 99])
    return {
        "mean": mean.reshape(-1).round(3).tolist(),
        "std": std.reshape(-1).round(3).tolist(),
        "levels": levels.round(3).tolist(),
    }


def _transfer(rgb, ref, amount):
    src = palette(rgb)
    stats = np.asarray([ref["mean"], ref["std"]], dtype=float)
    levels = np.asarray(ref["levels"], dtype=float)
    if (
        stats.shape != (2, 3)
        or levels.shape != (7,)
        or not np.isfinite(stats).all()
        or not np.isfinite(levels).all()
    ):
        raise ValueError("参考色彩数据无效")
    x = np.arange(256)
    lut = np.empty((1, 256, 3), np.float32)
    anchor, groups = np.unique(src["levels"], return_inverse=True)
    averaged = np.bincount(groups, weights=levels) / np.bincount(groups)
    lum = np.interp(x, anchor, averaged)
    # Preserve outlier detail by holding the offset beyond the end knots.
    lum += np.minimum(0, x - anchor[0]) + np.maximum(0, x - anchor[-1])
    lut[0, :, 0] = x + amount * 0.83 * (lum - x)
    for c in (1, 2):
        scale = np.clip((stats[1, c] + 2) / (src["std"][c] + 2), 0.4, 2.2)
        shift = np.clip(stats[0, c] - src["mean"][c], -38, 38)
        lut[0, :, c] = x + amount * ((x - src["mean"][c]) * (scale - 1) + shift)
    lut = np.clip(np.rint(lut), 0, 255).astype(np.uint8)
    out = np.empty_like(rgb)
    for sl in _rows(rgb):
        lab = cv.cvtColor(rgb[sl], cv.COLOR_RGB2LAB)
        out[sl] = cv.cvtColor(cv.LUT(lab, lut), cv.COLOR_LAB2RGB)
    return out


def _load(path, mode):
    with Image.open(path) as raw:
        return ImageOps.exif_transpose(raw).convert(mode)


def prepare(rgb, p):
    """Swap background using the original geometry before any warps."""
    pick = _choice(p, "换背景与追色", "backdrop")
    parts = p.get("_parts")
    if not pick or parts is None or not np.any(parts):
        return rgb
    h, w = rgb.shape[:2]
    if pick == 5:
        if not p.get("background"):
            return rgb
        bg = np.asarray(
            ImageOps.fit(_load(p["background"], "RGB"), (w, h), Image.Resampling.LANCZOS)
        )
    else:
        color = [(255, 255, 255), (64, 132, 215), (203, 31, 42), (216, 220, 224)][pick - 1]
        bg = np.broadcast_to(np.array(color, np.uint8), rgb.shape)
    alpha = (parts > 0).astype(np.uint8) * 255
    if alpha.shape != (h, w):
        alpha = cv.resize(alpha, (w, h), interpolation=cv.INTER_LINEAR)
    delta = _n(p, "matte_edge")
    if delta:
        r = max(1, round(abs(delta) * min(h, w) * 0.0001))
        kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        alpha = (cv.dilate if delta > 0 else cv.erode)(alpha, kernel)
    radius = max(0.7, min(h, w) * (0.002 + _n(p, "matte_soft", 0) * 0.00017))
    alpha = cv.GaussianBlur(alpha, (0, 0), radius)
    out = np.empty_like(rgb)
    for sl in _rows(rgb):
        a = alpha[sl, :, None].astype(np.float32) / 255
        out[sl] = np.rint(rgb[sl] * a + bg[sl] * (1 - a))
    return out


def _compose(rgb, p):
    group = "构图与边框"
    rot = _choice(p, group, "rotation")
    mirror = _choice(p, group, "mirror")
    if rot:
        rgb = cv.rotate(
            rgb, (cv.ROTATE_90_CLOCKWISE, cv.ROTATE_180, cv.ROTATE_90_COUNTERCLOCKWISE)[rot - 1]
        )
    if mirror:
        rgb = cv.flip(rgb, 2 - mirror)
    h, w = rgb.shape[:2]
    angle = _n(p, "straighten_angle", -30, 30)
    if angle:
        a = math.radians(abs(angle))
        zoom = math.cos(a) + max(w / h, h / w) * math.sin(a)
        mat = cv.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), angle, zoom)
        rgb = cv.warpAffine(
            rgb, mat, (w, h), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101
        )
    crop = _choice(p, group, "crop")
    ratio = _SIZES[crop]
    target = ratio[0] / ratio[1] if ratio else w / h
    scale = 1 / (1 + _n(p, "crop_zoom", 0) * 0.02)
    cw = max(1, round(min(w, h * target) * scale))
    ch = max(1, round(min(h, w / target) * scale))
    size = min(ch, cw)
    edge = round(size * _n(p, "frame", 0) * 0.001)
    extra = round(size * _n(p, "polaroid", 0) * 0.002)
    # When a ratio is locked, reserve the frame *inside* the canvas so
    # asymmetric instant-film margins never stretch the photograph.
    if crop:
        cw = max(1, cw - 2 * edge)
        ch = max(1, ch - 2 * edge - extra)
    x0 = round((w - cw) * (0.5 + _n(p, "crop_x") * 0.005))
    y0 = round((h - ch) * (0.5 + _n(p, "crop_y") * 0.005))
    rgb = np.ascontiguousarray(rgb[y0 : y0 + ch, x0 : x0 + cw])
    if edge or extra:
        pick = _choice(p, group, "frame_color")
        color = _COLORS[pick] if pick < len(_COLORS) else cv.mean(rgb)[:3]
        rgb = cv.copyMakeBorder(
            rgb, edge, edge + extra, edge, edge, cv.BORDER_CONSTANT, value=color
        )
    if crop in (7, 8):
        rgb = cv.resize(
            rgb, ratio, interpolation=cv.INTER_AREA if cw >= ratio[0] else cv.INTER_LANCZOS4
        )
    return rgb


def _font(size):
    for path in (
        "/run/host/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ):
        if Path(path).exists():
            return ImageFont.truetype(path, size, index=2)
    return ImageFont.truetype("DejaVuSans.ttf", size)


def _text(caption, size, p):
    style = _choice(p, "文字与贴纸", "font_style")
    color = _COLORS[_choice(p, "文字与贴纸", "font_color")]
    ink = (0, 0, 0) if sum(color) > 330 else (255, 255, 255)
    caption = caption.strip()[:500]
    draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    font = _font(max(1, round(size * (1 + _n(p, "font_size", -90) * 0.01))))
    options = dict(font=font, align="center", spacing=max(1, font.size // 6))
    x, y, r, b = draw.multiline_textbbox((0, 0), caption, **options)
    pad = max(2, font.size // 4)
    # Bound even very long captions before allocating the raster.
    if max(r - x, b - y) > 10_000 and font.size > 1:
        font = _font(max(1, int(font.size * 9900 / max(r - x, b - y))))
        pad = max(2, font.size // 4)
        options.update(font=font, spacing=max(1, font.size // 6))
        x, y, r, b = draw.multiline_textbbox((0, 0), caption, **options)
    stamp = Image.new(
        "RGBA", (max(1, math.ceil(r - x) + 2 * pad), max(1, math.ceil(b - y) + 2 * pad))
    )
    draw = ImageDraw.Draw(stamp)
    if style == 3:
        draw.rounded_rectangle(
            (0, 0, stamp.width - 1, stamp.height - 1), radius=pad, fill=(*ink, 150)
        )
    if style == 0:
        shift = max(1, font.size // 20)
        draw.multiline_text(
            (pad - x + shift, pad - y + shift), caption, fill=(*ink, 160), **options
        )
    draw.multiline_text(
        (pad - x, pad - y),
        caption,
        fill=color,
        stroke_fill=ink,
        stroke_width=max(1, font.size // 25) if style == 1 else 0,
        **options,
    )
    return stamp


def _overlay(out, stamp, key, p):
    h, w = out.shape[:2]
    angle = _n(p, key + "_angle", -180, 180)
    if angle:
        stamp = stamp.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    stamp.thumbnail((w, h), Image.Resampling.LANCZOS)
    x = round((w - stamp.width) * (0.5 + 0.005 * _n(p, key + "_x")))
    y = round((h - stamp.height) * (0.5 + 0.005 * _n(p, key + "_y")))
    layer = np.asarray(stamp)
    roi = out[y : y + stamp.height, x : x + stamp.width]
    opacity = 1 - _n(p, key + "_fade", 0) * 0.01
    for sl in _rows(roi):
        a = layer[sl, :, 3:4].astype(np.float32) * (opacity / 255.0)
        roi[sl] = np.rint((1 - a) * roi[sl] + a * layer[sl, :, :3])


def apply(rgb, p):
    """Reference colour, composition, then overlays in final image space."""
    mix = 0.6 + 0.01 * _n(p, "palette_mix", -60, 40)
    if p.get("palette") and mix > 0:
        rgb = _transfer(rgb, p["palette"], mix)
    rgb = _compose(rgb, p)
    caption = str(p.get("caption") or "").strip()
    if not caption and not p.get("sticker"):
        return rgb
    h, w = rgb.shape[:2]
    out = rgb.copy()
    order = (
        ("caption", "sticker")
        if _choice(p, "文字与贴纸", "sticker_layer")
        else ("sticker", "caption")
    )
    for key in order:
        if key == "caption" and caption:
            stamp = _text(caption, min(h, w) * 0.058, p)
        elif key == "sticker" and p.get("sticker"):
            stamp = _load(p["sticker"], "RGBA")
            side = min(h, w) * 0.26 * (1 + _n(p, "sticker_size", -95) * 0.01) ** 1.85
            factor = side / max(stamp.size)
            stamp = stamp.resize(
                (max(1, round(stamp.width * factor)), max(1, round(stamp.height * factor))),
                Image.Resampling.LANCZOS,
            )
        else:
            continue
        _overlay(out, stamp, key, p)
    return out
