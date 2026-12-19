"""Guangyan photo collages, rendered in RGB after all first-frame edits."""

from functools import lru_cache
import io
import math
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageCms, ImageOps

GROUPS = {
    "拼图": [
        ("tile_gap", "照片间距", 0, 100, 0),
        ("tile_margin", "外边距", 0, 100, 0),
        ("tile_round", "圆角", 0, 100, 0),
    ]
}
CHOICES = {
    "拼图": {
        "tile_layout": ["自动网格", "横向拼接", "竖向拼接", "首图在左", "首图在上", "双列", "三列"],
        "tile_ratio": ["比例 · 跟随首图", "1:1", "4:5", "3:4", "2:3", "16:9", "9:16", "3:2", "4:3"],
        "tile_color": [
            "底色 · 白",
            "底色 · 黑",
            "底色 · 米白",
            "底色 · 银灰",
            "底色 · 淡青",
            "底色 · 暖杏",
            "底色 · 藏蓝",
            "底色 · 首图均色",
        ],
        "tile_fit": ["居中裁剪", "完整留边"],
    }
}

MAX_SIDE = 8192
MAX_PIXELS = 24_000_000
_RATIOS = [None, 1, 4 / 5, 3 / 4, 2 / 3, 16 / 9, 9 / 16, 3 / 2, 4 / 3]
_COLORS = [
    (255, 255, 255),
    (14, 14, 16),
    (247, 241, 222),
    (212, 216, 222),
    (184, 220, 220),
    (239, 198, 168),
    (18, 44, 75),
]


def _choice(p, name):
    k = int(p.get(name, 0))
    return k if 0 <= k < len(CHOICES["拼图"][name]) else 0


def _amount(p, key):
    return min(100, max(0, float(p.get(key, 0)))) / 100


def _plan(n, mode):
    """Return column count, row count and (x, y, span) in cell coordinates."""
    if mode in (3, 4):
        # A leading image spans two or three cells in both directions.
        span = 2 if n in (2, 3, 5) else 3
        cols = math.ceil((n - 1) / span)
        cells = [(0, 0, span)]
        for i in range(n - 1):
            col, row = divmod(i, span)
            used = min(span, n - 1 - col * span)
            cells.append((span + col, row + (span - used) * 0.5, 1))
        if mode == 4:
            return span, span + cols, [(y, x, s) for x, y, s in cells]
        return span + cols, span, cells
    cols = min(n, {1: n, 2: 1, 5: 2, 6: 3}.get(mode, math.ceil(math.sqrt(n))))
    rows = math.ceil(n / cols)
    cells = []
    for i in range(n):
        row, col = divmod(i, cols)
        used = min(cols, n - row * cols)
        cells.append((col + (cols - used) * 0.5, row, 1))
    return cols, rows, cells


def _canvas(shape, n, p):
    h, w = shape[:2]
    cols, rows, cells = _plan(n, _choice(p, "tile_layout"))
    ratio = _RATIOS[_choice(p, "tile_ratio")] or w / h
    span = cells[0][2]
    # Do not inflate the main photo merely because it spans several cells.
    base_h = min(h, w / ratio) / span
    base_w = base_h * ratio
    short = min(base_w, base_h)
    gap = _amount(p, "tile_gap") * 0.18 * short
    pad = _amount(p, "tile_margin") * 0.32 * short
    width = base_w * cols + gap * (cols - 1) + 2 * pad
    height = base_h * rows + gap * (rows - 1) + 2 * pad
    scale = min(1.0, MAX_SIDE / max(width, height), math.sqrt(MAX_PIXELS / (width * height)))
    width, height = max(cols, int(width * scale)), max(rows, int(height * scale))
    if width * height > MAX_PIXELS:
        height = MAX_PIXELS // width
    boxes = []
    # Round shared boundaries together to avoid thin seams and lost rows.
    for x, y, size in cells:
        left = min(width - 1, round((pad + x * (base_w + gap)) * scale))
        top = min(height - 1, round((pad + y * (base_h + gap)) * scale))
        right = min(width, round((pad + (x + size) * (base_w + gap) - gap) * scale))
        bottom = min(height, round((pad + (y + size) * (base_h + gap) - gap) * scale))
        boxes.append((left, top, max(left + 1, right), max(top + 1, bottom)))
    return width, height, boxes


def _fit(image, w, h, contain):
    ih, iw = image.shape[:2]
    if contain:
        s = min(w / iw, h / ih)
        w, h = max(1, round(iw * s)), max(1, round(ih * s))
    else:
        s = min(iw / w, ih / h)
        cw, ch = max(1, round(w * s)), max(1, round(h * s))
        x, y = (iw - cw) // 2, (ih - ch) // 2
        image = image[y : y + ch, x : x + cw]
    if image.shape[:2] == (h, w):
        return image
    return cv.resize(
        image, (w, h), interpolation=cv.INTER_AREA if image.shape[1] >= w else cv.INTER_CUBIC
    )


def _read_tile(path, w, h, contain):
    # Same EXIF orientation and sRGB conversion as engine.read. For JPEG
    # previews, let the decoder reduce large images before materialization.
    with Image.open(path) as raw:
        orientation = raw.getexif().get(274, 1)
        if raw.format == "JPEG":
            size = (h, w) if orientation in (5, 6, 7, 8) else (w, h)
            raw.draft("RGB", size)
        if raw.width * raw.height > 64_000_000:
            raise ValueError("拼图附图过大，请先缩小到 6400 万像素以内")
        src = ImageOps.exif_transpose(raw)
        profile = src.info.get("icc_profile")
        if profile:
            icc = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            src = ImageCms.profileToProfile(
                src, icc, ImageCms.createProfile("sRGB"), outputMode="RGB"
            )
        elif src.mode != "RGB":
            src = src.convert("RGB")
        return _fit(np.asarray(src), w, h, contain).copy()


@lru_cache(maxsize=8)
def _small(path, modified, length, w, h, contain):
    # A per-worker preview cache. Keep at most eight one-megapixel RGB tiles.
    return _read_tile(path, w, h, contain)


def _tile(path, w, h, contain):
    if w * h > 1_000_000:
        return _read_tile(path, w, h, contain)
    stat = Path(path).stat()
    return _small(path, stat.st_mtime_ns, stat.st_size, w, h, contain)


def _corners(frame, radius, color):
    if radius <= 0:
        return
    r = min(radius, min(frame.shape[:2]) // 2)
    if not r:
        return
    # The centre and straight edges need no intermediate alpha buffer.
    y, x = np.ogrid[:r, :r]
    distance = np.hypot((x - r + 0.5).astype("f"), (y - r + 0.5).astype("f"))
    alpha = np.clip(r + 0.5 - distance, 0.0, 1.0)[:, :, None]
    for corner in (frame, frame[::-1], frame[:, ::-1], frame[::-1, ::-1]):
        patch = corner[:r, :r]
        patch[:] = np.rint(patch * alpha + np.float32(color) * (1 - alpha))


def apply(rgb, p):
    """Assemble the edited first photo and one to eight local file paths."""
    paths = p.get("tiles")
    if not paths:
        return rgb
    if not isinstance(paths, (tuple, list)) or len(paths) > 8:
        raise ValueError("拼图需要添加 1 到 8 张照片")
    width, height, boxes = _canvas(rgb.shape, len(paths) + 1, p)
    pick = _choice(p, "tile_color")
    color = _COLORS[pick] if pick < len(_COLORS) else np.rint(cv.mean(rgb)[:3]).astype("uint8")
    out = np.empty((height, width, 3), np.uint8)
    out[:] = color
    contain = bool(_choice(p, "tile_fit"))
    rounded = _amount(p, "tile_round")
    for i, (l, t, r, b) in enumerate(boxes):
        w, h = r - l, b - t
        tile = _fit(rgb, w, h, contain) if not i else _tile(paths[i - 1], w, h, contain)
        th, tw = tile.shape[:2]
        x, y = l + (w - tw) // 2, t + (h - th) // 2
        target = out[y : y + th, x : x + tw]
        target[:] = tile
        if rounded:
            _corners(target, round(min(tw, th) * rounded * 0.45), color)
        del tile
    return out
