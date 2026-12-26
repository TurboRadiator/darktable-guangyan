"""Camera-specific chroma residuals in *rendered* D50 Lab, never in sensor RGB."""

from functools import lru_cache
import lut3d
import cv2 as cv
import numpy as np
from cc_reference import LAB

# Bradford-adapted sRGB -> XYZ D50. Normalize by the white so grays stay neutral.
_XYZ = np.array(
    [
        [0.4360747, 0.3850649, 0.1430804],
        [0.2225045, 0.7168786, 0.0606169],
        [0.0139322, 0.0971045, 0.7141733],
    ]
)
_XYZ /= _XYZ.sum(axis=1, keepdims=True)
_RGB = np.linalg.inv(_XYZ)
_D = 6 / 29


def lab(rgb):
    rgb = np.asarray(rgb, dtype=np.float64)
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = lin @ _XYZ.T
    x, y, z = np.moveaxis(np.where(xyz > _D**3, np.cbrt(xyz), xyz / (3 * _D**2) + 4 / 29), -1, 0)
    return np.stack((116 * y - 16, 500 * (x - y), 200 * (y - z)), -1)


def rgb(values):
    light, a, b = np.moveaxis(values, -1, 0)
    y = (light + 16) / 116
    t = np.stack((y + a / 500, y, y - b / 200), -1)
    linear = np.where(t > _D, t**3, 3 * _D**2 * (t - 4 / 29)) @ _RGB.T
    # Fit out-of-gamut colors toward the same-luminance neutral to preserve lightness.
    gray = np.where(y > _D, y**3, 3 * _D**2 * (y - 4 / 29))[..., None]
    delta = linear - gray
    scale = np.minimum(
        gray / np.maximum(1e-14, -delta.min(-1, keepdims=True)),
        (1 - gray) / np.maximum(1e-14, delta.max(-1, keepdims=True)),
    )
    lin = np.clip(gray + delta * np.clip(scale, 0, 1), 0, 1)
    return np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - 0.055)


def de00(first, second):
    """CIEDE2000 with standard viewing weights kL=kC=kH=1."""
    l1, a1, b1 = np.moveaxis(np.asarray(first, dtype=float), -1, 0)
    l2, a2, b2 = np.moveaxis(np.asarray(second, dtype=float), -1, 0)

    def ratio(c):
        return np.sqrt(c**7 / (c**7 + 25**7))

    factor = 1.5 - 0.5 * ratio((np.hypot(a1, b1) + np.hypot(a2, b2)) / 2)
    a1, a2 = a1 * factor, a2 * factor
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    h1 = np.degrees(np.arctan2(b1, a1)) % 360
    h2 = np.degrees(np.arctan2(b2, a2)) % 360
    dh = h2 - h1
    zero = c1 * c2 == 0
    wrap = np.abs(dh) > 180 + 1e-12
    dh = np.where(zero, 0, np.where(wrap, dh - np.sign(dh) * 360, dh))
    total = h1 + h2
    h = np.where(zero, total, (total + np.where(wrap, np.where(total < 360, 360, -360), 0)) / 2)
    c = (c1 + c2) / 2

    def cos(d):
        return np.cos(np.radians(d))

    t = 1 - 0.17 * cos(h - 30) + 0.24 * cos(2 * h) + 0.32 * cos(3 * h + 6) - 0.20 * cos(4 * h - 63)
    v = ((l1 + l2) / 2 - 50) ** 2
    dl = (l2 - l1) / (1 + 0.015 * v / np.sqrt(20 + v))
    dc = (c2 - c1) / (1 + 0.045 * c)
    dH = 2 * np.sqrt(c1 * c2) * np.sin(np.radians(dh / 2)) / (1 + 0.015 * c * t)
    r = -2 * ratio(c) * np.sin(np.radians(60 * np.exp(-(((h - 275) / 25) ** 2))))
    return np.sqrt(dl**2 + dc**2 + dH**2 + r * dc * dH)


def _features(lab_values):
    # Allow chroma response to vary with lightness. Bound extrapolation in the tails.
    ab = lab_values[..., 1:]
    l = np.clip((lab_values[..., :1] - 60) / 30, -1, 1)
    return np.concatenate([ab, l * ab], axis=-1)


def _fit(x, y):
    f = _features(x)
    gram = f.T @ f
    # Regularize toward identity, without introducing a tint on the neutral axis.
    return np.linalg.solve(gram + 0.01 * np.trace(gram) * np.eye(4), f.T @ (y - x)[:, 1:])


def map_rgb(source, matrix, tone=None):
    v = lab(source)
    m = np.asarray(matrix, dtype=float)
    if m.shape != (4, 2) or not np.isfinite(m).all() or np.linalg.norm(m, 2) > 0.85:
        raise ValueError("色度校正超出范围，请检查白平衡、曝光和色卡方向")
    v[..., 1:] += _features(v) @ m
    if tone is not None:
        t = np.asarray(tone, dtype=float)
        if (
            t.shape != (2, 8)
            or not np.isfinite(t).all()
            or np.any(np.diff(t) <= 0)
            or np.any(t[:, 0] != 0)
            or np.any(t[:, -1] != 100)
        ):
            raise ValueError("灰阶曲线无效")
        v[..., 0] = np.interp(v[..., 0], *t)
    return rgb(v)


@lru_cache(maxsize=6)
def bake(matrix, tone):
    grid = lut3d.grid(33)
    values = map_rgb(grid, matrix, tone).astype("f")
    # Trilinear interpolation on the gray diagonal also depends on six
    # off-axis vertices. Set the mean of each equally weighted triplet
    # to the linear interpolation of the diagonal endpoints, in gamut.
    i = np.arange(len(grid))
    gray = grid[i, i, i, 0] if tone is None else values[i, i, i].mean(-1)
    values[i, i, i] = gray[:, None]
    for count in (1, 2):
        offsets = np.eye(3, dtype=int)
        if count == 2:
            offsets = 1 - offsets
        where = tuple(np.moveaxis(i[:-1, None, None] + offsets, -1, 0))
        v = values[where].astype(float)
        goal = ((3 - count) * gray[:-1] + count * gray[1:])[:, None, None]
        # Redistribute any residual only among the vertices with headroom.
        for _ in range(3):
            residual = goal - v.sum(axis=1, keepdims=True)
            free = np.where(residual > 0, v < 1, v > 0)
            v = np.clip(v + free * residual / np.maximum(1, free.sum(axis=1, keepdims=True)), 0, 1)
        values[where] = v
    return values


def fit(patches, version="2014"):
    """Fit 18 chromatic patches. Fit the optional tone curve on neutrals only."""
    s = np.asarray(patches, dtype=float)
    if s.shape != (24, 3) or not np.isfinite(s).all() or s.min() < 0 or s.max() > 1:
        raise ValueError("需要按顺序排列的 24 块 sRGB 色样，范围 0–1")
    if version not in LAB:
        raise ValueError("未知的色卡版本")
    source = lab(s)
    target = np.asarray(LAB[version])
    gray = source[18:]
    if (
        np.max(np.diff(gray[:, 0])) >= -1
        or gray[0, 0] - gray[-1, 0] < 36
        or np.linalg.norm(gray[:, 1:], axis=1).max() > 11
    ):
        raise ValueError("灰阶不符合预期，请检查四角顺序、反光和白平衡")
    if np.count_nonzero(((s[:18] < 0.001) | (s[:18] > 0.999)).any(axis=1)) > 2:
        raise ValueError("色块过曝或欠曝，请调整曝光")
    before = de00(source[:18], target[:18])
    if before.mean() > 24 or before.max() > 42:
        raise ValueError("采样与参考色差过大，请检查是否选中标准色卡的色块中心")
    anchors = np.stack([gray[::-1, 0], target[18:][::-1, 0]])
    tone = np.column_stack((np.zeros(2), anchors, np.full(2, 100.0)))
    if np.min(np.diff(tone[0])) < 0.1:
        raise ValueError("黑白色块已剪切，请重新曝光")
    # Three fixed folds. No predicted chromatic patch contributes to its own fit.
    result = dict(
        matrix=_fit(source[:18], target[:18]).tolist(),
        version=version,
        tone=tone.tolist(),
        before=float(before.mean()),
        count=18,
    )
    for mode in ("chroma", "chart"):
        after = np.empty(18)
        for i in range(3):
            test = np.arange(18) % 3 == i
            matrix = _fit(source[:18][~test], target[:18][~test])
            grid = bake(
                tuple(map(tuple, matrix)), tuple(map(tuple, tone)) if mode == "chart" else None
            )
            raw = np.rint(s[:18][test] * 65535).astype("u2")
            pred = lut3d.apply(raw[None], grid)[0] / 65535
            after[test] = de00(lab(pred), target[:18][test])
        result[mode] = dict(
            after=float(after.mean()),
            improved=int((after < before).sum()),
            worst=float(after.max()),
        )
    return result


def centers(corners):
    """Corner patch centers A1,A6,D6,D1. Accept any rotation of the chart."""
    c = np.float32(corners)
    if (
        c.shape != (4, 2)
        or not np.isfinite(c).all()
        or not cv.isContourConvex(c)
        or cv.contourArea(c) <= 0
    ):
        raise ValueError("请按深肤色、蓝绿、黑、白的顺序点击四个色块中心")
    m = cv.getPerspectiveTransform(np.float32([[0, 0], [5, 0], [5, 3], [0, 3]]), c)
    grid = np.float32([[x, y] for y in range(4) for x in range(6)])
    return cv.perspectiveTransform(grid[None], m)[0]


def sample(image, uv):
    """Sample robust medians inside the chart from the unedited, full-size frame."""
    h, w = image.shape[:2]
    pts = centers(np.asarray(uv) * [w, h]).reshape(4, 6, 2)
    gap = min(np.linalg.norm(np.diff(pts, axis=i), axis=-1).min() for i in (0, 1))
    if gap < 12:
        raise ValueError("色卡太小，请使用更清晰的正面照片")
    r = max(2, round(0.16 * gap))
    result = []
    for x, y in np.rint(pts.reshape(-1, 2)).astype(int):
        if not (r <= x < w - r and r <= y < h - r):
            raise ValueError("色块超出图片范围")
        pixels = image[y - r : y + r + 1, x - r : x + r + 1].reshape(-1, 3)
        dark, mid, light = np.percentile(pixels, [5, 50, 95], axis=0) / np.iinfo(image.dtype).max
        if np.max(light - dark) > 0.18:
            raise ValueError("取样区域不均匀，请避开边框、反光和阴影")
        result.append(mid)
    return np.array(result)
