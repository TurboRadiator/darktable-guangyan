"""光颜 — original display-referred RGB looks and local, non-generative effects.

The apply function accepts H×W×3 uint8 or uint16 sRGB in RGB order. It does not mutate
the caller's frame or parameters. Large float working buffers are row-bounded.
"""

from functools import lru_cache

import cv2 as cv
import numpy as np


def _controls(items):
    return [(key, name, 0 if positive else -100, 100, 0) for key, name, positive in items]


_HUES = (
    ("red", "红", 0),
    ("orange", "橙", 30),
    ("yellow", "黄", 60),
    ("green", "绿", 120),
    ("aqua", "青", 180),
    ("blue", "蓝", 233),
    ("purple", "紫", 275),
    ("magenta", "洋红", 320),
)

GROUPS = {
    "光影调节": _controls(
        [
            ("auto_light", "智能优化", 1),
            ("brilliance", "光感", 0),
            ("exposure", "曝光", 0),
            ("brightness", "亮度", 0),
            ("contrast", "对比度", 0),
            ("highlights", "高光", 0),
            ("shadows", "阴影", 0),
            ("whites", "白色色阶", 0),
            ("blacks", "黑色色阶", 0),
        ]
    ),
    "色彩调节": _controls(
        [
            ("temperature", "色温", 0),
            ("tint", "色调", 0),
            ("saturation", "饱和度", 0),
            ("vibrance", "鲜艳度", 0),
            ("hue_shift", "色相偏移", 0),
            ("fade", "褪色", 1),
            ("split_dark", "暗部冷暖", 0),
            ("split_light", "亮部冷暖", 0),
            ("split_dark_tint", "暗部绿紫", 0),
            ("split_light_tint", "亮部绿紫", 0),
        ]
    ),
    "质感细节": _controls(
        [
            ("global_texture", "纹理", 0),
            ("structure", "结构", 0),
            ("sharpen", "锐化", 1),
            ("dehaze", "去雾", 0),
            ("luma_noise", "亮度降噪", 1),
            ("chroma_noise", "彩色降噪", 1),
        ]
    ),
    "人像光效": _controls(
        [
            ("flash", "直闪补光", 1),
            ("subject_light", "主体明暗", 0),
            ("rim_light", "逆光描边", 1),
            ("bg_blur", "背景虚化", 1),
            ("bg_dim", "背景压暗", 1),
            ("bg_bw", "背景褪色", 1),
            ("bg_warm", "背景冷暖", 0),
            ("bg_pixel", "背景马赛克", 1),
        ]
    ),
    "胶片特效": _controls(
        [
            ("grain", "银盐颗粒", 1),
            ("bloom", "高光柔雾", 1),
            ("diffusion", "柔焦", 1),
            ("halation", "红色光晕", 1),
            ("vignette", "暗角 / 亮角", 0),
            ("light_leak", "漏光", 1),
            ("dispersion", "镜头色散", 1),
            ("flicker", "扫描线", 1),
        ]
    ),
    "创意特效": _controls(
        [
            ("motion", "动感模糊", 1),
            ("zoom_blur", "径向变焦", 1),
            ("gauss", "高斯模糊", 1),
            ("pixelate", "像素化", 1),
            ("paint", "油彩", 1),
            ("poster", "色调分层", 1),
            ("sketch", "铅笔素描", 1),
            ("negative", "负片", 1),
        ]
    ),
}
PART_KEYS = tuple(row[0] for row in GROUPS["人像光效"])
for _letter, _label in (("h", "色相"), ("s", "饱和度"), ("l", "明度")):
    GROUPS["HSL · " + _label] = _controls(
        [("hsl_" + _letter + "_" + color, name + "色" + _label, 0) for color, name, _ in _HUES]
    )
GROUPS["曲线 · 三点"] = _controls(
    [
        ("curve_" + channel + "_" + level, color + " · " + label, 0)
        for channel, color in (("all", "整体"), ("r", "红"), ("g", "绿"), ("b", "蓝"))
        for level, label in (("low", "暗部"), ("mid", "中间调"), ("high", "亮部"))
    ]
)

# Original colour recipes. Tone anchors at input codes 0, 64, 128, 192, 255;
# shadow and highlight RGB offsets; colour retention; red and green channel
# weights for the neutral axis (blue is the remainder).
_RECIPES = [
    ("自然 · 晴日", (2, 67, 137, 200, 254), (0, 1, 2), (3, 1, -3), 1.10, 0.26, 0.64),
    ("人像 · 奶杏", (14, 77, 146, 205, 253), (5, 0, -2), (5, 0, -9), 0.86, 0.32, 0.59),
    ("人像 · 清透", (4, 71, 146, 206, 255), (-3, 1, 7), (0, 1, 3), 0.92, 0.34, 0.58),
    ("胶片 · 黄昏", (13, 61, 123, 194, 250), (6, -1, 3), (11, 1, -17), 0.94, 0.30, 0.58),
    ("电影 · 青橙", (6, 51, 125, 196, 247), (-11, 7, 11), (14, 3, -13), 1.08, 0.27, 0.61),
    ("人像 · 粉樱", (16, 75, 141, 207, 253), (7, -3, 6), (7, -3, 0), 0.90, 0.32, 0.60),
    ("人像 · 白瓷", (5, 73, 152, 213, 255), (1, 4, 8), (1, 4, 4), 0.74, 0.41, 0.52),
    ("人像 · 暖砂", (10, 59, 134, 200, 249), (4, 0, -3), (10, 3, -10), 0.78, 0.33, 0.57),
    ("自然 · 初春", (7, 71, 137, 205, 251), (-3, 3, 3), (3, 5, -4), 1.14, 0.29, 0.62),
    ("自然 · 海盐", (12, 72, 131, 197, 250), (-5, 4, 9), (-7, 4, 9), 0.95, 0.25, 0.65),
    ("自然 · 松林", (5, 53, 121, 186, 239), (-6, 6, 4), (0, 3, -6), 0.82, 0.25, 0.63),
    ("CCD · 蓝时刻", (5, 48, 132, 212, 255), (-6, 1, 14), (3, -2, 7), 1.21, 0.29, 0.59),
    ("CCD · 蜜光", (1, 54, 140, 216, 255), (5, 0, 1), (12, 4, -10), 1.14, 0.30, 0.63),
    ("胶片 · 淡青", (18, 68, 128, 195, 247), (-4, 7, 8), (2, 4, -6), 0.81, 0.25, 0.64),
    ("胶片 · 旧报", (25, 74, 129, 188, 237), (8, 3, -7), (10, 4, -12), 0.56, 0.28, 0.61),
    ("胶片 · 负冲", (5, 46, 126, 202, 249), (7, -4, 12), (-3, 9, -9), 1.24, 0.33, 0.56),
    ("电影 · 午夜", (5, 45, 99, 167, 229), (-6, 3, 14), (-2, 3, 8), 0.76, 0.25, 0.65),
    ("电影 · 天台", (7, 51, 124, 191, 244), (-7, 6, 6), (5, 6, -8), 0.68, 0.28, 0.63),
    ("电影 · 霓虹", (2, 42, 116, 204, 253), (7, -6, 17), (-9, 6, 12), 1.34, 0.28, 0.56),
    ("美食 · 橘糖", (2, 62, 143, 207, 254), (3, 0, -4), (9, 2, -10), 1.31, 0.31, 0.60),
    ("美食 · 轻乳", (18, 85, 151, 210, 252), (2, 1, 0), (3, 1, -4), 0.98, 0.30, 0.58),
    ("风光 · 晴空", (1, 49, 134, 203, 252), (-1, 3, 5), (0, 0, 4), 1.30, 0.27, 0.64),
    ("风光 · 火山", (2, 41, 118, 197, 253), (6, 1, -5), (16, 4, -16), 1.16, 0.29, 0.62),
    ("风光 · 旷野", (9, 60, 127, 191, 247), (0, 4, 1), (8, 3, -8), 0.69, 0.26, 0.66),
    ("黑白 · 深墨", (0, 36, 124, 216, 255), (0, 0, 0), (0, 0, 0), 0, 0.30, 0.60),
    ("黑白 · 铂银", (13, 65, 141, 202, 249), (0, 0, 0), (0, 0, 0), 0, 0.48, 0.43),
    ("黑白 · 雾蓝", (19, 63, 130, 196, 248), (-6, 2, 9), (-2, 0, 5), 0, 0.21, 0.65),
    ("黑白 · 棕印", (16, 58, 126, 190, 240), (7, 1, -7), (13, 4, -11), 0, 0.36, 0.55),
]
LOOKS = ["原图"] + [recipe[0] for recipe in _RECIPES]


def _white(frame):
    return int(np.iinfo(frame.dtype).max)


def _codes(values, white):
    # Pixel arithmetic stays at native precision. The constants for some
    # creative recipes use the nominal range 0..255, always as floats.
    return np.clip(values + 0.5, 0, white).astype(np.uint16 if white == 65535 else np.uint8)


def _rows(frame):
    h, w = frame.shape[:2]
    stride = max(1, min(320, 420000 // w))
    for i in range(0, h, stride):
        yield slice(i, min(i + stride, h))


def _gray(im):
    return cv.cvtColor(im, cv.COLOR_RGB2GRAY)


def _blur(im, sigma):
    # For broad kernels, decimate the low-frequency signal before convolution.
    h, w = im.shape[:2]
    skip = max(1, int(sigma / 3.5))
    if skip > 1:
        small = cv.resize(im, (max(1, w // skip), max(1, h // skip)), interpolation=cv.INTER_AREA)
        soft = cv.GaussianBlur(small, (0, 0), sigma / skip)
        return cv.resize(soft, (w, h), interpolation=cv.INTER_LINEAR)
    return cv.GaussianBlur(im, (0, 0), max(0.4, sigma))


def _pixel(im, size):
    h, w = im.shape[:2]
    small = cv.resize(im, (max(w // size, 1), max(h // size, 1)), interpolation=cv.INTER_AREA)
    return cv.resize(small, (w, h), interpolation=cv.INTER_NEAREST)


def _curve(values, white):
    # Shape-preserving Hermite interpolation, including at a change of slope.
    y = np.asarray(values, dtype=np.float64)
    x = np.linspace(0, 4, white + 1)
    i = np.minimum(x.astype(int), 3)
    t = x - i
    d = np.diff(y)
    m = np.r_[d[0], np.zeros(3), d[-1]]
    same = d[1:] * d[:-1] > 0
    m[1:-1][same] = 2 * d[:-1][same] * d[1:][same] / (d[:-1][same] + d[1:][same])
    return (1 - t) ** 2 * ((1 + 2 * t) * y[i] + t * m[i]) + t * t * (
        (3 - 2 * t) * y[i + 1] + (t - 1) * m[i + 1]
    )


def _tone(frame, q):
    white = _white(frame)
    x = np.linspace(0, 1, white + 1)
    if q["auto_light"]:
        step = max(1, max(frame.shape[:2]) // 700)
        sample = _gray(frame[::step, ::step])
        low, med, high = np.percentile(sample, [0.7, 50, 99.3]) / white
        # Gentle histogram stretch and a capped midpoint correction.
        l = min(0.09, low * 0.55)
        r = max(0.91, 1 - (1 - high) * 0.50)
        z = np.clip((x - l) / (r - l), 0, 1)
        z = z + np.clip(0.46 - (med - l) / (r - l), -0.14, 0.17) * 3 * z * (1 - z)
        x += (z - x) * q["auto_light"]
    if q["exposure"]:
        # Linear-light exposure. A shoulder with unit initial slope maps
        # over-range highlights back to white; white itself stays white.
        e = 2 ** (q["exposure"] * 1.65)
        if e > 1:
            linear = (x**2.2) * e
            u = np.maximum(0, linear - 0.55)
            x = (np.minimum(0.55, linear) + u / (1 + u * (1 / 0.45 - 1 / (e - 0.55)))) ** (1 / 2.2)
        else:
            x *= e ** (1 / 2.2)
    mid = 4 * x * (1 - x)
    shadow = (1 - x) ** 2
    light = x * x
    x += (
        0.25 * q["brightness"] * (0.38 + 0.62 * mid)
        + 0.21 * q["brilliance"] * mid * (1.3 - x)
        + 0.355 * q["shadows"] * shadow * (0.23 + 1.55 * mid)
        + 0.355 * q["highlights"] * light * (0.23 + 1.55 * mid)
        + 0.22 * q["whites"] * light**2
        + 0.22 * q["blacks"] * shadow**2
    )
    x = 0.5 + (x - 0.5) * (1 + 0.71 * q["contrast"])
    lut = _codes(white * x, white)
    return cv.LUT(frame, lut)


def _channels(frame, q):
    white = _white(frame)
    x = np.linspace(0, 1, white + 1)[:, None]
    result = np.broadcast_to(255 * x, (white + 1, 3)).copy()
    for channel in ("all", "r", "g", "b"):
        controls = [q[f"curve_{channel}_{level}"] for level in ("low", "mid", "high")]
        if not any(controls):
            continue
        anchors = np.arange(5) * 63.75
        anchors[1:4] += np.asarray(controls) * 52
        curve = _curve(anchors, white)
        if channel == "all":
            result[:] = curve[:, None]
        else:
            n = "rgb".index(channel)
            result[:, n] = np.interp(result[:, n], np.linspace(0, 255, white + 1), curve)
    result += (
        q["temperature"] * np.array([31.0, 3.0, -34.0]) + q["tint"] * np.array([16.0, -25.0, 14.0])
    ) * (0.4 + 2.4 * x * (1 - x))
    for region, weight in (("dark", (1 - x) ** 1.55), ("light", x**1.55)):
        result += weight * (
            q["split_" + region] * np.array([33.0, 2.0, -34.0])
            + q["split_" + region + "_tint"] * np.array([15.0, -28.0, 15.0])
        )
    result += q["fade"] * (46 - 72 * x)
    return cv.LUT(frame, _codes(result * (white / 255), white).reshape(1, -1, 3))


def _hsl(frame, q):
    # Hue-sector controls overlap with a cosine taper around the red wrap.
    white = _white(frame)
    centers = np.array([a for _, _, a in _HUES])
    controls = np.array([[q["hsl_" + k + "_" + color] for k in "hsl"] for color, _, _ in _HUES])
    controls = np.vstack((controls[-1], controls, controls[0]))
    ext = np.r_[centers[-1] - 360, centers, 360]
    # Dense hue weights limit banding where neighbouring sectors overlap.
    density = 64 if white > 255 else 1
    x = np.arange(360 * density) / density
    idx = np.searchsorted(ext, x, side="right") - 1
    t = (0.5 - 0.5 * np.cos(np.pi * (x - ext[idx]) / (ext[idx + 1] - ext[idx])))[:, None]
    table = (controls[idx] * (1 - t) + controls[idx + 1] * t).astype(np.float32)
    result = np.empty_like(frame)
    for sl in _rows(frame):
        rgb = frame[sl].astype(np.float32) * (1 / white)
        px = cv.cvtColor(rgb, cv.COLOR_RGB2HLS)
        hue, light, sat = cv.split(px)
        dh, ds, dl = cv.split(table[np.rint(hue * density).astype(np.int32) % len(table)])
        # Prevent neutral pixels from acquiring a hue-dependent offset.
        chroma = sat * (1 - np.abs(2 * light - 1))
        weight = np.minimum(1.0, chroma * 11)
        hue += q["hue_shift"] * 180 + dh * 32
        hue %= 360
        sat *= (1 + ds * weight) * (1 + q["saturation"])
        sat += sat * (1 - np.minimum(sat, 1.0)) * q["vibrance"]
        np.clip(sat, 0, 1, out=sat)
        light += dl * weight * (light * (1 - light))
        result[sl] = _codes(
            cv.cvtColor(cv.merge((hue, light, sat)), cv.COLOR_HLS2RGB) * white, white
        )
    return result


def _detail(frame, q, scale):
    src = frame
    white = _white(frame)
    factor = white / 255
    if q["chroma_noise"]:
        ycc = cv.cvtColor(src, cv.COLOR_RGB2YCrCb)
        for channel in (1, 2):
            c = ycc[:, :, channel]
            c[:] = cv.addWeighted(
                c, 1 - q["chroma_noise"], _blur(c, 2.3 * scale), q["chroma_noise"], 0
            )
        src = cv.cvtColor(ycc, cv.COLOR_YCrCb2RGB)
        del ycc, c
    gray = _gray(src)
    y = gray
    if q["luma_noise"]:
        # OpenCV's bilateral filter accepts float32 but not uint16. A two-row
        # halo is sufficient for its 5-pixel kernel.
        y = np.empty_like(gray)
        value = q["luma_noise"]
        for sl in _rows(gray):
            top = max(0, sl.start - 2)
            band = gray[top : sl.stop + 2].astype(np.float32)
            smooth = cv.bilateralFilter(band, 5, factor * (12 + 37 * value), 2.1)
            smooth = smooth[sl.start - top : sl.stop - top]
            y[sl] = _codes(gray[sl].astype(np.float32) * (1 - value) + value * smooth, white)
        del band, smooth
    if q["sharpen"]:
        gain = 1.55 * q["sharpen"]
        y = cv.addWeighted(y, 1 + gain, _blur(y, 0.72 * scale), -gain, 0)
    if q["global_texture"]:
        fine, medium = _blur(y, 0.73 * scale), _blur(y, 3.1 * scale)
        if y is gray:
            y = gray.copy()
        for sl in _rows(y):
            delta = fine[sl].astype(np.float32) - medium[sl]
            y[sl] = _codes(y[sl] + q["global_texture"] * delta, white)
        del fine, medium
    if q["structure"]:
        gain = 0.78 * q["structure"]
        y = cv.addWeighted(y, 1 + gain, _blur(y, 14 * scale), -gain, 0)
    if q["dehaze"]:
        amount = q["dehaze"]
        dark = np.empty_like(gray)
        for sl in _rows(src):
            dark[sl] = np.min(src[sl], axis=2)
        dark = cv.erode(dark, np.ones((9, 9), np.uint8))
        y = cv.addWeighted(
            y, 1 + 0.20 * amount, _blur(dark, 10 * scale), -0.4 * amount, -8 * factor * amount
        )
        del dark
    if y is gray:
        return src
    # A chroma-adjusted source is private, so it can also hold the output.
    result = src if src is not frame else np.empty_like(frame)
    for sl in _rows(frame):
        delta = y[sl].astype(np.int32) - gray[sl]
        result[sl] = np.clip(src[sl] + delta[:, :, None], 0, white)
    return result


def _background_blur(frame, mask, radius):
    # Background-only normalized convolution. Short radii use overlapping
    # float strips. For broad blur, work on a smaller masked signal.
    h, w = mask.shape
    scale = max(1, int(radius / 4))
    matte = cv.bitwise_not(mask)
    out = np.empty_like(frame)
    white = _white(frame)
    if scale == 1:
        margin = int(np.ceil(4 * radius))
        for sl in _rows(frame):
            top = max(0, sl.start - margin)
            region = slice(top, sl.stop + margin)
            keep = slice(sl.start - top, sl.stop - top)
            a = matte[region].astype(np.float32) / 255
            den = np.maximum(cv.GaussianBlur(a, (0, 0), radius)[keep], 1e-6)
            for i in range(3):
                plane = cv.GaussianBlur(frame[region, :, i] * a, (0, 0), radius)[keep]
                out[sl, :, i] = _codes(plane / den, white)
        return out
    size = (max(1, w // scale), max(1, h // scale))
    alpha = cv.resize(matte, size, interpolation=cv.INTER_AREA).astype(np.float32)
    den = np.maximum(cv.GaussianBlur(alpha, (0, 0), radius / scale), 1)
    del alpha
    for i in range(3):
        layer = cv.copyTo(frame[:, :, i], matte)
        small = cv.resize(layer, size, interpolation=cv.INTER_AREA).astype(np.float32)
        del layer
        plane = cv.GaussianBlur(small, (0, 0), radius / scale) * 255 / den
        out[:, :, i] = cv.resize(_codes(plane, white), (w, h))
        del small, plane
    return out


def _portrait(frame, q, parts, scale):
    if parts is None or not np.any(parts):
        return frame
    h, w = frame.shape[:2]
    if parts.shape != (h, w):
        parts = cv.resize(parts, (w, h), interpolation=cv.INTER_NEAREST)
    white = _white(frame)
    factor = white / 255
    mask = (parts > 0).astype(np.uint8) * 255
    bg = frame
    if q["bg_blur"]:
        bg = _background_blur(frame, mask, max(0.6, 25 * scale * q["bg_blur"]))
    if q["bg_pixel"]:
        size = max(2, round(scale * (5 + 56 * q["bg_pixel"])))
        bg = _pixel(bg, size)
    mask = _blur(mask, 2.8 * scale)
    halo = _blur(mask, 16 * scale) if q["rim_light"] else None
    out = np.empty_like(frame)
    for sl in _rows(frame):
        a = mask[sl, :, None].astype(np.float32) / 255
        far = bg[sl].astype(np.float32)
        if q["bg_bw"]:
            far += q["bg_bw"] * (_gray(far)[:, :, None] - far)
        far += np.array([34, 3, -34], np.float32) * (q["bg_warm"] * factor)
        far *= 1 - 0.63 * q["bg_dim"] - 0.20 * q["flash"]
        near = frame[sl].astype(np.float32)
        lift = 0.28 * q["flash"] + 0.45 * q["subject_light"]
        near += lift * ((white - near) if lift > 0 else near)
        if q["flash"]:
            near += q["flash"] * factor * np.array([3, 5, 10], np.float32)
        image = a * near + (1 - a) * far
        if halo is not None:
            rim = abs(a - halo[sl, :, None] / np.float32(255))
            image += rim * np.array([212, 165, 104], np.float32) * (q["rim_light"] * factor)
        out[sl] = _codes(image, white)
    return out


def _film(frame, q, scale):
    h, w = frame.shape[:2]
    white = _white(frame)
    factor = white / 255
    if q["dispersion"]:
        shift = max(1, int(6 * q["dispersion"] * scale))
        displaced = np.empty_like(frame)
        for sl in _rows(frame):
            band = cv.copyMakeBorder(frame[sl], 0, 0, shift, shift, cv.BORDER_REFLECT_101)
            displaced[sl, :, 0] = band[:, :w, 0]
            displaced[sl, :, 1] = frame[sl, :, 1]
            displaced[sl, :, 2] = band[:, 2 * shift :, 2]
        frame = displaced
        del displaced, band
    if q["diffusion"]:
        value = q["diffusion"] * 0.84
        frame = cv.addWeighted(frame, 1 - value, _blur(frame, 3.5 * scale), value, 0)
    if q["halation"] or q["bloom"]:
        peak = cv.subtract(_gray(frame), 150 * factor)
        if q["bloom"]:
            light = _blur(peak, 19 * scale)
        if q["halation"]:
            red = cv.subtract(_blur(peak, 7 * scale), peak)
        del peak
    rng = np.random.default_rng(6253)
    x = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    y = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    out = np.empty_like(frame)
    for sl in _rows(frame):
        values = frame[sl].astype(np.float32)
        if q["bloom"]:
            values += light[sl, :, None] * q["bloom"] * 1.35 * (1 - values / white)
        if q["halation"]:
            values += red[sl, :, None] * np.array([1.5, 0.47, 0.12], np.float32) * q["halation"]
        if q["light_leak"]:
            leak = np.exp(
                -2.2 * (x + 1.1 - 0.14 * y[sl]) ** 2 - 0.88 * (y[sl] + 0.55) ** 2
            ) + 0.18 * np.exp(-78 * (x + 0.76 - y[sl] * 0.06) ** 2)
            values += (
                leak[:, :, None] * np.array([185, 75, 12], np.float32) * (q["light_leak"] * factor)
            )
        if q["vignette"]:
            amount = np.minimum(1, (x * x + y[sl] ** 2) * 0.6) ** 1.65 * q["vignette"]
            values -= amount[:, :, None] * (values if q["vignette"] > 0 else white - values) * 0.83
        if q["grain"]:
            noise = rng.standard_normal(values.shape[:2], dtype=np.float32)
            values += noise[:, :, None] * (q["grain"] * 19 * factor)
        if q["flicker"]:
            freq = max(3, round(scale * 4))
            scan = np.cos(
                np.arange(sl.start, sl.stop, dtype=np.float32) * np.float32(2 * np.pi / freq)
            )
            values *= 1 + ((scan[:, None, None] - 0.5) * 0.17 * q["flicker"])
        out[sl] = _codes(values, white)
    return out


def _creative(frame, q, scale):
    h, w = frame.shape[:2]
    white = _white(frame)
    if q["motion"]:
        width = 2 * max(1, round(20 * scale * q["motion"])) + 1
        frame = cv.blur(frame, (width, 1))
    if q["zoom_blur"]:
        center = ((w - 1) * 0.5, (h - 1) * 0.5)
        zoomed = np.empty_like(frame)
        matrices = [
            cv.getRotationMatrix2D(center, 0, 1 + 0.014 * i * q["zoom_blur"]) for i in range(10)
        ]
        for sl in _rows(frame):
            accum = np.zeros_like(frame[sl], dtype=np.float32)
            for mat in matrices:
                warp = mat.copy()
                warp[1, 2] -= sl.start
                accum += cv.warpAffine(
                    frame, warp, (w, sl.stop - sl.start), borderMode=cv.BORDER_REFLECT_101
                )
            zoomed[sl] = _codes(accum * 0.1, white)
        frame = zoomed
        del zoomed, accum
    if q["gauss"]:
        frame = _blur(frame, max(0.55, 20 * q["gauss"] * scale))
    if q["pixelate"]:
        frame = _pixel(frame, max(2, round(scale * (4 + 46 * q["pixelate"]))))
    if q["paint"]:
        # Edge-aware palette reduction with smoothed colour bands.
        factor = min(1.0, 1400 / max(h, w))
        small = cv.resize(
            frame,
            (max(1, round(w * factor)), max(1, round(h * factor))),
            interpolation=cv.INTER_AREA,
        )
        small = small.astype(np.float32)
        for _ in range(2):
            small = cv.bilateralFilter(small, 7, 45 * (white / 255), 7)
        # Intentional stylization into broad paint bands, independent of depth.
        step = 16 * (white / 255)
        ink = _codes(np.rint(small / step) * step, white)
        style = cv.resize(_blur(ink, 0.8), (w, h), interpolation=cv.INTER_CUBIC)
        frame = cv.addWeighted(frame, 1 - q["paint"], style, q["paint"], 0)
        del style, ink, small
    if q["poster"]:
        levels = round(3 + 22 * (1 - q["poster"]))
        lut = _codes(np.rint(np.linspace(0, levels, white + 1)) * white / levels, white)
        frame = cv.LUT(frame, lut)
    if q["sketch"]:
        source = _gray(frame)
        mono = cv.divide(source, np.maximum(_blur(source, 6 * scale), 1), scale=236 * (white / 255))
        sketch = np.empty_like(frame)
        value = q["sketch"]
        for sl in _rows(frame):
            edge = cv.cvtColor(mono[sl], cv.COLOR_GRAY2RGB)
            sketch[sl] = cv.addWeighted(frame[sl], 1 - value, edge, value, 0)
        frame = sketch
        del source, mono, sketch
    if q["negative"]:
        value = q["negative"]
        frame = cv.LUT(
            frame, _codes((1.0 - 2 * value) * np.arange(white + 1) + white * value, white)
        )
    return frame


@lru_cache(maxsize=32)
def _look_tables(index, white):
    _, anchors, dark, bright, chroma, red, green = _RECIPES[index - 1]
    gray_axis = np.array([red, green, 1 - red - green], np.float32)
    matrix = chroma * np.eye(3, dtype=np.float32) + (1 - chroma) * gray_axis[None, :]
    t = np.linspace(0, 1, white + 1)[:, None]
    ramps = _curve(anchors, white)[:, None] + np.array(dark) * (1 - t) + np.array(bright) * t
    return matrix, _codes(ramps * (white / 255), white).reshape(1, -1, 3)


_KEYS = {name: tuple(k for k, *_ in controls) for name, controls in GROUPS.items()}
_LIMITS = {k: (lo, hi) for rows in GROUPS.values() for k, _, lo, hi, _ in rows}


def apply(img, p):
    """Run active operations, followed by a single strength-mixed look."""
    if img.dtype not in (np.uint8, np.uint16):
        raise TypeError("Expected uint8 or uint16 RGB pixels")
    q = {k: min(hi, max(lo, float(p.get(k, 0)))) / 100.0 for k, (lo, hi) in _LIMITS.items()}
    active = {name for name, keys in _KEYS.items() if any(q[k] for k in keys)}
    frame = img
    scale = max(0.45, min(frame.shape[:2]) / 1100.0)
    if "光影调节" in active:
        frame = _tone(frame, q)
    if (
        any(
            q[k]
            for k in (
                "temperature",
                "tint",
                "fade",
                "split_dark",
                "split_light",
                "split_dark_tint",
                "split_light_tint",
            )
        )
        or "曲线 · 三点" in active
    ):
        frame = _channels(frame, q)
    if any(name.startswith("HSL") for name in active) or any(
        q[k] for k in ("saturation", "vibrance", "hue_shift")
    ):
        frame = _hsl(frame, q)
    if "质感细节" in active:
        frame = _detail(frame, q, scale)
    if "人像光效" in active:
        frame = _portrait(frame, q, p.get("_parts"), scale)
    if "创意特效" in active:
        frame = _creative(frame, q, scale)
    if "胶片特效" in active:
        frame = _film(frame, q, scale)
    look = int(p.get("look", 0))
    amount = max(0.0, min(1.0, float(p.get("strength", 80)) / 100))
    if 0 < look < len(LOOKS) and amount:
        matrix, lut = _look_tables(look, _white(frame))
        result = np.empty_like(frame)
        for sl in _rows(frame):
            processed = cv.LUT(cv.transform(frame[sl], matrix), lut)
            result[sl] = cv.addWeighted(frame[sl], 1 - amount, processed, amount, 0)
        frame = result
    return frame
