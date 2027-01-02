"""Local portrait colour and texture tools. RGB uint8 or uint16 in/out.

Face Mesh indices are in image space. A person's adjustments are computed as
bounded RGB corrections, never by scaling the original photograph up or down.
Body skin and hair use the optional, image-wide selfie segmentation classes.
Illumination models use continuous float32 values on a 0..255 scale. No
rounding or depth conversion is needed until a correction reaches the output.
"""

import cv2 as cv
import numpy as np


def _controls(*items):
    return [(key, name, -100 if signed else 0, 100, 0) for key, name, *signed in items]


GROUPS = {
    "肤质精修": _controls(
        ("smooth", "磨皮"),
        ("even_skin", "匀肤"),
        ("blemish", "淡化痘斑"),
        ("texture", "皮肤肌理", 1),
        ("matte", "祛油光"),
    ),
    "细纹与眼周": _controls(
        ("wrinkle", "全脸淡纹"),
        ("forehead_lines", "抬头纹"),
        ("folds", "法令纹"),
        ("crow_feet", "眼尾纹"),
        ("dark_circle", "黑眼圈"),
        ("eye_bags", "眼袋与泪沟"),
    ),
    "肤色": _controls(
        ("whiten", "自然美白"),
        ("skin_temp", "冷暖肤色", 1),
        ("rosy", "红润", 1),
        ("de_red", "褪红"),
        ("body_whiten", "身体美白 · 全图"),
    ),
    "面部光影": _controls(
        ("face_light", "面部补光", 1),
        ("sculpt", "立体修容", 1),
        ("nose_shade", "鼻影"),
        ("highlight", "高光"),
        ("cheek_light", "苹果肌提亮"),
    ),
    "眼妆": _controls(
        ("bright_eyes", "亮眼"),
        ("iris", "瞳孔清晰"),
        ("brows", "眉色深浅", 1),
        ("shadow", "眼影"),
        ("liner", "眼线"),
        ("tear_bag", "卧蚕"),
        ("eyelid", "双眼皮线"),
    ),
    "唇颊与牙齿": _controls(
        ("blush", "腮红"),
        ("blush_tone", "腮红偏色 · 玫瑰 ↔ 杏", 1),
        ("lip", "唇色"),
        ("lip_tone", "唇色偏色 · 莓 ↔ 橘", 1),
        ("gloss", "唇部光泽"),
        ("teeth", "白牙"),
    ),
    "发色与光泽": _controls(
        ("hair_depth", "发色深浅 · 全图", 1),
        ("hair_tone", "冷暖发色 · 全图", 1),
        ("hair_gloss", "秀发光泽 · 全图"),
    ),
}
PART_KEYS = ("body_whiten", "hair_depth", "hair_tone", "hair_gloss")
FACE_KEYS = tuple(k for group in GROUPS.values() for k, *_ in group if k not in PART_KEYS)
LIMITS = {k: (lo, hi) for group in GROUPS.values() for k, _, lo, hi, _ in group}

OVAL = [
    10,
    338,
    297,
    332,
    284,
    251,
    389,
    356,
    454,
    323,
    361,
    288,
    397,
    365,
    379,
    378,
    400,
    377,
    152,
    148,
    176,
    149,
    150,
    136,
    172,
    58,
    132,
    93,
    234,
    127,
    162,
    21,
    54,
    103,
    67,
    109,
]
LIPS = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146]
MOUTH = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95]
# Outer to inner corner, with matching pairs along the two eyelids.
EYES = (
    (
        [33, 246, 161, 160, 159, 158, 157, 173, 133],
        [33, 7, 163, 144, 145, 153, 154, 155, 133],
        [70, 63, 105, 66, 107, 55, 65, 52, 53, 46],
        468,
    ),
    (
        [263, 466, 388, 387, 386, 385, 384, 398, 362],
        [263, 249, 390, 373, 374, 380, 381, 382, 362],
        [300, 293, 334, 296, 336, 285, 295, 282, 283, 276],
        473,
    ),
)


def _clamp(t):
    return np.clip(t, 0.0, 1.0)


def _rise(t, lo, hi):
    u = _clamp((t - lo) / (hi - lo))
    return u * u * (3.0 - 2.0 * u)


def _blur(array, sigma):
    # Three box passes approximate a Gaussian at large radii in O(pixels).
    if sigma <= 0.24:
        return array
    if sigma < 3.3:
        return cv.GaussianBlur(array, (0, 0), sigma)
    for r in (int(sigma), round(sigma - 0.5), round(sigma - 0.25)):
        array = cv.blur(array, (r * 2 + 1, r * 2 + 1))
    return array


def _length(vector):
    return float(np.linalg.norm(vector))


class _Region:
    def __init__(self, src, xy):
        self.xy = xy
        horiz = xy[263] - xy[33]
        vertical = xy[152] - xy[10]
        self.u = horiz / max(1.0, _length(horiz))
        self.v = vertical / max(1.0, _length(vertical))
        self.unit = 0.5 * (_length(xy[454] - xy[234]) + 0.82 * _length(vertical))
        self.shape = src.shape[:2]

    def empty(self):
        return np.zeros(self.shape, np.float32)

    def poly(self, ids, feather=0.01, grow=0.0):
        return self.path(self.xy[ids], feather, grow, True)

    def path(self, points, feather=0.01, width=0.01, fill=False):
        a = self.empty()
        pts = np.rint(points * 16).astype(np.int32)
        if fill:
            cv.fillPoly(a, [pts], 1, shift=4)
        if width:
            cv.polylines(a, [pts], fill, 1, max(1, round(width * self.unit)), shift=4)
        return _blur(a, self.unit * feather)

    def spot(self, c, rx, ry, axis=None):
        # Project onto perpendicular axes so profiles and rolled heads keep
        # their shape. The cheek may supply its own cheekbone direction.
        if isinstance(c, int):
            c = self.xy[c]
        a = self.empty()
        rx = max(0.9, self.unit * rx)
        ry = max(0.9, self.unit * ry)
        r = 2.8 * max(rx, ry) + 1.0
        x0, y0 = np.maximum(0, np.floor(c - r).astype(int))
        x1, y1 = np.minimum(self.shape[::-1], np.ceil(c + r).astype(int))
        if x1 <= x0 or y1 <= y0:
            return a
        x = np.arange(x0, x1, dtype=np.float32)[None, :] - c[0]
        y = np.arange(y0, y1, dtype=np.float32)[:, None] - c[1]
        axis = self.u if axis is None else axis
        u = (axis[0] * x + axis[1] * y) / rx
        v = (axis[0] * y - axis[1] * x) / ry
        a[y0:y1, x0:x1] = np.exp(-0.5 * (u * u + v * v))
        return a


def _skin_mean(plane, weight, sigma):
    """Normalise by contributing skin only, including for fine detail."""
    total = _blur(weight, sigma)
    # No eligible neighbours means no colour correction. Zero-weight
    # targets must also stay out of subsequent nonlinear filters.
    return np.divide(
        _blur(plane * weight, sigma), total, out=np.zeros_like(plane), where=total > 1e-5
    )


def _masks(r, y, cr, cb, parts, protect=True):
    oval = r.poly(OVAL, 0.018)
    edge = r.poly(LIPS, 0.011, 0.034)
    for top, bottom, brow, _ in EYES:
        edge = np.maximum(edge, r.poly(top + bottom[-2:0:-1], 0.009, 0.029))
        edge = np.maximum(edge, r.poly(brow, 0.010, 0.020))
    for ids in ([98, 97, 2, 326, 327], [129, 98], [358, 327]):
        edge = np.maximum(edge, r.path(r.xy[ids], 0.009, 0.019))
    allowed = oval * (1.0 - _rise(edge, 0.03, 0.77))
    # Estimate typical skin chroma from this face, including dark complexions
    # and warm/cool light, instead of requiring a fixed range of RGB values.
    sample = allowed > 0.82
    if parts is not None:
        face = parts == 3
        if protect or np.count_nonzero(face & sample) > 0.17 * np.count_nonzero(sample):
            # Feather inward: avoid colour correction outside the semantic
            # mask, including along the edges of glasses and the hairline.
            allowed *= face * _rise(_blur(face.astype(np.float32), r.unit * 0.009), 0.43, 0.97)
            sample &= face
        else:
            allowed *= _blur((parts != 1).astype(np.float32), 0.009 * r.unit)
    if sample.sum() < 5:
        return oval, r.empty(), 0.0, 0.0
    m_cr, m_cb = float(np.median(cr[sample])), float(np.median(cb[sample]))
    med = float(np.median(y[sample]))
    chroma = (cr - m_cr) ** 2 + (cb - m_cb) ** 2
    allowed *= 1.0 - 0.94 * _rise(chroma, 17**2, 45**2)
    # Suppress thin dark hair, spectacle frames and high-contrast boundaries.
    allowed *= _rise(y, med * 0.20, med * 0.64)
    sigma = max(0.7, r.unit * 0.006)
    if protect:
        # Thin frames and strands can be smaller than a segmentation cell.
        allowed *= 1 - _rise(chroma, 37**2, 45**2)
        fine = abs(y - _skin_mean(y, allowed, sigma))
        allowed *= 1.0 - _rise(fine, 19, 53)
    else:
        fine = abs(y - _blur(y, sigma))
        allowed *= 1.0 - 0.9 * _rise(fine, 19, 53)
    return oval, allowed, m_cr, m_cb


def _light_envelope(r, parts):
    """Continuous support for light, independent of the skin-texture mask."""
    # The upper contour of the mesh commonly sits below the hairline. Extend
    # towards the forehead, then taper through the boundary. Do not square the
    # oval or cut holes for the eyelids, nostrils, lips, and darker skin.
    ring = r.xy[OVAL].copy()
    top = _rise((r.xy[9] - ring) @ r.v / r.unit, 0.02, 0.23)
    ring -= (0.065 * r.unit * top[:, None]) * r.v
    envelope = r.path(ring, 0.043, 0.015, True)
    if parts is None:
        return envelope
    core = _rise(r.poly(OVAL, 0.038), 0.66, 0.98)
    observed = parts == 3
    if np.count_nonzero(observed & (core > 0.70)) > 0.12 * np.count_nonzero(core > 0.70):
        # Fall back to the mesh inside the face if the segmenter mistakes
        # a shadow for background. Keep the true exterior fully protected.
        visible = _rise(_blur(observed.astype(np.float32), r.unit * 0.023), 0.42, 0.95)
        visible *= observed
        envelope *= np.maximum(visible, core)
    hair = _blur((parts == 1).astype(np.float32), r.unit * 0.013)
    return envelope * (1.0 - _rise(hair, 0.18, 0.82))


def _cheeks(r):
    """Two connected soft lobes along each projected zygomatic arch."""
    field = r.empty()
    for ala, side, apple, front, ridge, high in [
        (98, 234, 205, 101, 50, 117),
        (327, 454, 425, 330, 280, 346),
    ]:
        xy = r.xy
        # Suppress the far cheek when a profile leaves no visible space.
        span = float(np.abs((xy[side] - xy[ala]) @ r.u)) / r.unit
        if span < 0.07:
            continue
        near = 0.56 * xy[apple] + 0.44 * xy[front]
        outer = 0.62 * xy[ridge] + 0.38 * xy[high]
        axis = outer - near
        if _length(axis) < 0.015 * r.unit:
            continue
        axis /= _length(axis)
        reach = min(0.119, 0.29 * span)
        height = min(0.082, 0.050 + 0.08 * span)
        base = r.spot(0.78 * near + 0.22 * outer, reach, height, axis)
        sweep = r.spot(outer, 0.86 * reach, 0.65 * height, axis)
        field += _rise(span, 0.07, 0.22) * (0.79 * base + 0.31 * sweep)
    return _clamp(field)


def _lighting(s, r, mask, parts, rgb, delta, gain):
    """Relight at native precision while preserving black and white endpoints."""
    light = _light_envelope(r, parts)
    if s["face_light"]:
        # A soft per-channel tone curve keeps the deepest shadow and specular
        # detail intact. Only the weighting mask is spatially smoothed.
        for channel in range(3):
            c = rgb[..., channel].astype(np.float32) / (255 * gain)
            delta[..., channel] += 152.0 * s["face_light"] * light * c * (1.0 - c)
    # Feature modelling edits are narrower and should avoid nostrils, lips
    # and eyes. Blur the skin weight to prevent a hard cut at those features.
    if not any(s[k] for k in ("sculpt", "nose_shade", "highlight", "cheek_light")):
        return
    local = r.empty()
    if s["sculpt"]:
        center = r.spot(4, 0.25, 0.49)
        contour = r.spot(132, 0.14, 0.26) + r.spot(361, 0.14, 0.26)
        local += (center * 12.0 - contour * 20.0) * s["sculpt"]
    if s["nose_shade"]:
        local += (
            r.spot(6, 0.037, 0.13) * 9
            - 14 * (r.spot(122, 0.035, 0.109) + r.spot(351, 0.035, 0.109))
        ) * s["nose_shade"]
    if s["highlight"]:
        local += (
            r.spot(9, 0.125, 0.089) * 14
            + r.spot(197, 0.036, 0.114) * 21
            + r.spot(4, 0.044, 0.032) * 12
            + r.spot(18, 0.095, 0.049) * 10
        ) * s["highlight"]
    if s["cheek_light"]:
        local += _cheeks(r) * 18 * s["cheek_light"]
    weight = _blur(mask, r.unit * 0.021)
    delta += (local * light * (0.28 + 0.72 * weight))[..., None]


def _pigment(y, cr, amount, tone, lip=False):
    """Subtle chroma shifts with weaker pigment in shadows and on shiny skin."""
    coverage = _rise(y, 4, 91) * (1.0 - 0.85 * _rise(y, 175, 250))
    # Strongly coloured skin and lips need less incremental red. Use one
    # scalar for all channels so attenuating pigment cannot reverse its hue.
    coverage *= 1.0 - 0.63 * _rise(cr, 155 if lip else 147, 195 if lip else 182)
    if lip:
        red, blue, lum = 28 - 2 * tone, -8 - 16 * tone, -6 + 2 * tone
    else:
        red, blue, lum = 14 - 2 * tone, -3 - 9 * tone, -0.7 + 0.9 * tone
    # Cr/Cb to RGB. The low luma term leaves local texture intact.
    tint = np.float32([lum + 1.403 * red, lum - 0.714 * red - 0.344 * blue, lum + 1.773 * blue])
    return (coverage * amount)[..., None] * tint


def _skin(s, r, mask, m_cr, m_cb, y, cr, cb, delta):
    unit, xy = r.unit, r.xy

    def add(luma):
        delta[:] += (luma * mask)[..., None]

    def colour(colour_weight, rgb):
        delta[:] += (colour_weight * mask)[..., None] * np.asarray(rgb, np.float32)

    def avg(a, scale):
        # Avoid pulling lashes, lips, hair or background colour into the skin.
        a = a.astype(np.float32, copy=False)
        sig = max(0.65, unit * scale)
        if s["protect_skin"]:
            return _skin_mean(a, mask, sig)
        return _blur(mask * a, sig) / np.maximum(0.001, _blur(mask, sig))

    if s["smooth"] or s["texture"]:
        micro = y - (avg(y, 0.0028) if s["protect_skin"] else _blur(y, max(0.6, unit * 0.0028)))
        if s["smooth"]:
            d = avg(y, 0.013) - y
            # Keep fine pore texture; smooth most strongly across mid frequencies.
            add(s["smooth"] * (d * 0.91 + micro * 0.33) * (1.0 - _rise(abs(d), 12, 38)))
        if s["texture"]:
            add(s["texture"] * np.clip(micro, -10.0, 10.0) * 0.96)

    if s["even_skin"] or s["smooth"] or s["blemish"]:
        cr_diff = avg(cr, 0.034) - cr
        cb_diff = avg(cb, 0.034) - cb
        chroma_mix = min(0.94, 0.72 * s["even_skin"] + 0.26 * s["smooth"])
        if s["blemish"]:
            # Neighbourhood outliers: dark spots and local redness, excluding
            # deep edges. Repair with local colour plus part of the high band.
            d = avg(y, 0.018) - y
            red = _rise(-cr_diff, 3.2, 11)
            speck = _rise(d, 6, 21) * (1.0 - _rise(d, 27, 55))
            spots = np.maximum(red, speck)
            spot = avg(spots, 0.002) if s["protect_skin"] else _blur(spots, max(0.5, unit * 0.002))
            spot *= s["blemish"]
            add(spot * np.clip(d, -14, 28) * 0.88)
            chroma_mix += (1.0 - chroma_mix) * spot
        colour(chroma_mix * cr_diff, (1.403, -0.714, 0))
        colour(chroma_mix * cb_diff, (0, -0.344, 1.773))
        if s["even_skin"]:
            diff = avg(y, 0.048) - y
            add(0.62 * s["even_skin"] * np.clip(diff, -16, 16))
            colour(0.21 * s["even_skin"] * (m_cr - cr), (1.403, -0.714, 0))
            colour(0.21 * s["even_skin"] * (m_cb - cb), (0, -0.344, 1.773))

    if s["matte"]:
        hotspot = _rise(y - avg(y, 0.060), 3, 32)
        desat = 1.0 - _rise(abs(cr - 128) + abs(cb - 128), 5, 28)
        a = s["matte"] * (0.73 * hotspot + 0.27 * desat) * _rise(y, 95.0, 202.0)
        add(-36 * a)
        colour(a, ((m_cr - 128) * 0.42, 0, (m_cb - 128) * 0.53))

    if any(
        s[k] for k in ("wrinkle", "forehead_lines", "folds", "crow_feet", "eye_bags", "dark_circle")
    ):
        w = np.full(y.shape, s["wrinkle"], np.float32)
        if s["forehead_lines"]:
            w += s["forehead_lines"] * r.spot(151, 0.26, 0.115)
        if s["folds"]:
            for ids in ([98, 203, 206, 216, 57], [327, 423, 426, 436, 287]):
                # Rounded corridor from nostril to the outer corner of the lip.
                corridor = r.path(xy[ids], 0.024, 0.069)
                w += s["folds"] * corridor
                add(s["folds"] * corridor * _clamp((avg(y, 0.055) - y) / 18) * 11)
        for top, bottom, _, _ in EYES:
            if s["crow_feet"]:
                corner = xy[top[0]]
                pos = corner + 0.23 * (corner - xy[top[-1]]) + 0.026 * unit * r.v
                w += s["crow_feet"] * r.spot(pos, 0.080, 0.067)
            under = xy[bottom[4]] + 0.065 * unit * r.v
            area = r.spot(under, 0.102, 0.056)
            if s["dark_circle"]:
                ref = avg(y, 0.099)
                a = s["dark_circle"] * area * (0.22 + 0.78 * _rise(ref - y, -5, 24))
                add(a * 27)
                colour(a * (m_cr - cr), (0.74, -0.37, 0))
                colour(a * (m_cb - cb), (0, -0.18, 0.92))
            if s["eye_bags"]:
                a = area * s["eye_bags"]
                add(a * np.clip(avg(y, 0.049) - y, -18.0, 25.0) * 0.85)
                w += a
        # A black top-hat finds narrow dark troughs, not broad shadows.
        base = avg(y, 0.0023) if s["protect_skin"] else _blur(y, max(0.55, unit * 0.0023))
        rad = max(1, round(unit * 0.011))
        kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * rad + 1, 2 * rad + 1))
        valley = cv.morphologyEx(base, cv.MORPH_CLOSE, kernel) - base
        add(_clamp(w) * np.clip(0.77 * valley + 0.23 * (avg(base, 0.019) - base), -5, 22))

    if s["whiten"]:
        add(s["whiten"] * (13 + 10 * (1 - y / 255.0)))
        colour(s["whiten"] * (cr - 128), (-0.19, 0.06, 0.0))
        colour(s["whiten"] * (cb - 128), (0, 0.03, -0.35))
    if s["de_red"]:
        colour(s["de_red"] * np.maximum(0.0, cr - max(130, m_cr - 5)), (-1.14, 0.42, 0.12))
    if s["skin_temp"]:
        colour(s["skin_temp"], (15.0, 1.0, -19.0))
    if s["rosy"]:
        colour(s["rosy"], (17.0, -6.0, -0.5))
    if s["blush"] or s["blush_tone"]:
        hue = s["blush_tone"]
        strength = s["blush"] + (1 - s["blush"]) * 0.16 * abs(hue)
        cheeks = _cheeks(r)
        # Keep pigment off the bridge and sides of the nose even at a yaw.
        nose = r.path(xy[[168, 6, 197, 4, 2]], 0.036, 0.19)
        alpha = strength * cheeks * mask * (1.0 - _rise(nose, 0.06, 0.40))
        delta[:] += _pigment(y, cr, alpha, hue)


def _eyes(s, r, mask, y, cr, cb, delta):
    unit, xy = r.unit, r.xy
    for top, bottom, brow, iris in EYES:
        upper, lower = xy[top], xy[bottom]
        eye_width = _length(upper[-1] - upper[0])
        if eye_width < max(3, unit * 0.06):
            continue
        eye = r.poly(top + bottom[-2:0:-1], 0.0045)
        if s["bright_eyes"]:
            # Bring out scleral whites and subtly lift the iris. Preserve black.
            whites = _rise(y, 58.0, 144.0) * (1.0 - _rise(abs(cr - 128) + abs(cb - 128), 21, 55))
            a = eye * s["bright_eyes"]
            lift = (whites * 24 + 7 * _rise(y, 22, 87)) * (1.0 - 0.55 * _rise(y, 172, 251))
            delta += (a * lift)[..., None]
            delta[..., 0] -= a * whites * (cr - 128) * 0.32
            delta[..., 2] -= a * whites * (cb - 128) * 0.38
        if s["iris"] and len(xy) >= iris + 5:
            center = xy[iris]
            radius = np.median(np.linalg.norm(xy[iris + 1 : iris + 5] - center, axis=1))
            radius = float(np.clip(radius, 0.06 * eye_width, 0.29 * eye_width))
            disk = r.empty()
            cv.circle(
                disk, tuple(np.rint(center * 16).astype(int)), round(16 * radius), 1, -1, shift=4
            )
            disk = _blur(disk, 0.0035 * unit) * eye
            contrast = y - _blur(y, max(1.0, 0.51 * radius))
            delta += (s["iris"] * disk * (7 + np.clip(0.77 * contrast, -19.0, 21.0)))[..., None]
        if s["brows"]:
            brows = r.poly(brow, 0.011)
            ink = 1.0 - _rise(y - _blur(y, max(1.0, 0.043 * unit)), -36.0, 11.0)
            delta -= (s["brows"] * 26 * brows * (0.27 + 0.73 * ink))[..., None]
        if s["shadow"]:
            guide = xy[brow[-1:-6:-1]]  # both lines run outer-to-inner
            # Upper lid is the space between the eye and lower edge of brow.
            control = 0.48 * guide + 0.52 * upper[::2]
            area = r.path(np.concatenate([upper, control[::-1]]), 0.016, 0, True)
            area *= 1.0 - _rise(eye, 0.01, 0.38)
            powder = area * s["shadow"] * _rise(y, 15, 98)
            delta += powder[..., None] * np.float32([-10, -23, -19])
        if s["liner"]:
            # Extend a short taper towards the temple, with an antialiased edge.
            wing = upper[0] + 0.10 * (upper[0] - upper[-1]) - 0.052 * eye_width * r.v
            start = r.path(np.vstack((wing, upper[:5])), 0.0036, 0.012)
            end = r.path(upper[3:-1], 0.0035, 0.007)
            ink = np.maximum(start, 0.72 * end) * s["liner"]
            delta -= (ink * np.minimum(y * 0.56, 55.0))[..., None]
        if s["tear_bag"]:
            rail = lower[1:-1] + r.v * (0.105 * eye_width)
            hl = r.path(rail, 0.0076, 0.022)
            sh = r.path(rail + r.v * (0.075 * eye_width), 0.006, 0.011)
            delta += ((19 * hl - 11 * sh) * s["tear_bag"] * mask)[..., None]
        if s["eyelid"]:
            crease = upper.copy()
            crease -= (
                np.sin(np.linspace(0.1, np.pi - 0.1, len(upper), dtype=np.float32))[:, None]
                * r.v
                * 0.128
                * eye_width
            )
            shade = r.path(crease, 0.005, 0.009)
            hl = r.path(crease + 0.037 * eye_width * r.v, 0.004, 0.006)
            delta += ((11 * hl - 29 * shade) * (1.0 - eye) * s["eyelid"])[..., None]


def _lips(s, r, y, cr, cb, delta):
    unit, xy = r.unit, r.xy
    inside = r.poly(MOUTH, 0.003)
    if s["teeth"] and _length(xy[13] - xy[14]) > 0.016 * unit:
        # Require a visible mouth opening and bright, nearly neutral teeth.
        strength = inside * _rise(y, 85.0, 156.0) * (1.0 - _rise(abs(cr - 128), 10.0, 27.0))
        strength *= s["teeth"] * (1.0 - _rise(abs(cb - 128), 26.0, 45.0))
        delta += (strength * np.minimum(29.0, (255.0 - y) * 0.62))[..., None]
        delta[..., 0] -= strength * (cr - 128) * 0.70
        delta[..., 2] -= strength * (cb - 128) * 1.31
    if s["lip"] or s["lip_tone"] or s["gloss"]:
        lips = r.poly(LIPS, 0.007) * (1.0 - _rise(inside, 0.02, 0.42))
        if s["lip"] or s["lip_tone"]:
            hue = s["lip_tone"]
            intensity = s["lip"] + (1.0 - s["lip"]) * 0.16 * abs(hue)
            delta += _pigment(y, cr, lips * intensity, hue, lip=True)
        if s["gloss"]:
            spec = _rise(y - _blur(y, max(1.0, unit * 0.015)), 0.0, 19.0)
            highlight = r.spot((xy[14] + xy[17]) * 0.5, 0.087, 0.013)
            delta += (lips * s["gloss"] * (spec * 23 + highlight * 10))[..., None]


def _face(result, face, s, parts):
    # Limit temporary storage on very large portraits. Transferring only the
    # delta preserves native image detail, even beyond processing resolution.
    xy = np.asarray(face, dtype=np.float32)
    if xy.ndim != 2 or len(xy) < 468 or xy.shape[1] < 2 or not np.isfinite(xy).all():
        return
    xy = xy[:, :2]
    box = xy[OVAL]
    span = float(np.ptp(box, axis=0).max())
    if span < 12:
        return
    margin = (0.18 if any(s[k] for k, *_ in GROUPS["面部光影"]) else 0.08) * span + 3.0
    x0, y0 = np.maximum(0, np.floor(box.min(axis=0) - margin).astype(int))
    x1, y1 = np.minimum(result.shape[1::-1], np.ceil(box.max(axis=0) + margin).astype(int))
    if x1 <= x0 + 5 or y1 <= y0 + 5:
        return
    target = result[y0:y1, x0:x1]
    roi = target
    seg = parts[y0:y1, x0:x1] if parts is not None else None
    scale = min(1.0, 1320 / max(roi.shape[:2]))
    if scale < 1.0:
        roi = cv.resize(roi, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
        if seg is not None:
            seg = cv.resize(seg, roi.shape[1::-1], interpolation=cv.INTER_NEAREST)
    r = _Region(roi, (xy - np.array([x0, y0], np.float32)) * scale)
    if r.unit < 7.0:
        return
    gain = 257.0 if target.dtype == np.uint16 else 1.0
    if gain == 1.0:
        y, cr, cb = cv.split(cv.cvtColor(roi, cv.COLOR_RGB2YCrCb).astype(np.float32))
    else:
        # OpenCV float YCrCb uses a 0.5 neutral point, even when the input
        # scale is not 0..1. Retain the fractional code values on all planes.
        continuous = roi.astype(np.float32)
        continuous /= gain
        y, cr, cb = cv.split(cv.cvtColor(continuous, cv.COLOR_RGB2YCrCb))
        del continuous
        cr += 127.5
        cb += 127.5
    skin_parts = seg
    if scale < 1 and s["protect_skin"] and seg is not None:
        # A reduced RGB pixel can cover skin and a wire or hair. Reject
        # mixed footprints before estimating colour or texture, not after.
        coverage = cv.resize(
            (parts[y0:y1, x0:x1] == 3).astype("uint8") * 255,
            roi.shape[1::-1], interpolation=cv.INTER_AREA,
        )
        skin_parts = np.where(coverage == 255, seg, np.uint8(0))
    oval, mask, m_cr, m_cb = _masks(r, y, cr, cb, skin_parts, s["protect_skin"])
    delta = np.zeros(roi.shape, np.float32)
    _skin(s, r, mask, m_cr, m_cb, y, cr, cb, delta)
    if scale < 1 and s["protect_skin"] and skin_parts is not None:
        # Inward guard for the bilinear footprint when expanding corrections.
        delta[cv.erode((skin_parts == 3).astype("uint8"), None) == 0] = 0
    if any(s[k] for k, *_ in GROUPS["眼妆"]):
        _eyes(s, r, mask, y, cr, cb, delta)
    if any(s[k] for k in ("lip", "lip_tone", "gloss", "teeth")):
        _lips(s, r, y, cr, cb, delta)
    delta *= oval[..., None]
    if any(s[k] for k, *_ in GROUPS["面部光影"]):
        _lighting(s, r, mask, seg, roi, delta, gain)
    # Prevent an extreme stack of individually sensible settings clipping.
    delta *= (1.0 / np.maximum(1.0, np.max(abs(delta), axis=2) / 72))[..., None]
    delta *= gain
    maximum = 255.0 * gain
    if scale < 1.0:
        # Upsample just the correction, in bounded bands. Keep the original
        # full-resolution pixel (including its low bits) as the base.
        h, w = target.shape[:2]
        sx, sy = delta.shape[1] / w, delta.shape[0] / h
        rows = max(1, 320000 // w)
        for start in range(0, h, rows):
            tile = target[start : start + rows]
            transform = np.float32([[sx, 0, 0.5 * sx - 0.5], [0, sy, (start + 0.5) * sy - 0.5]])
            d = cv.warpAffine(
                delta,
                transform,
                (w, len(tile)),
                flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
                borderMode=cv.BORDER_REPLICATE,
            )
            d += tile
            tile[:] = np.rint(np.clip(d, 0.0, maximum, out=d), out=d)
    else:
        delta += target
        target[:] = np.rint(np.clip(delta, 0.0, maximum, out=delta), out=delta)


def _body_hair(result, s, parts):
    # Work in stripes with a halo so memory stays bounded on full sensor files.
    h, w = result.shape[:2]
    gain = 257.0 if result.dtype == np.uint16 else 1.0
    maximum = 255.0 * gain
    sigma = max(1.0, min(h, w) * 0.004)
    halo = int(sigma * 4 + 4)
    rows = min(192, max(1, 480000 // w))
    for start in range(0, h, rows):
        end = min(start + rows, h)
        a, b = max(0, start - halo), min(h, end + halo)
        target = result[start:end]
        seg = parts[a:b]
        cut = slice(start - a, end - a)
        if s["body_whiten"] and np.any(seg[cut] == 2):
            weight = _rise(_blur((seg == 2).astype(np.float32), sigma)[cut], 0.47, 0.97) * (
                seg[cut] == 2
            )
            weight *= s["body_whiten"]
            old = target.astype(np.float32)
            lift = np.array([17.0, 19.0, 23.0], np.float32) * gain
            old += weight[..., None] * (lift + 0.065 * (136 * gain - old))
            target[:] = np.rint(np.clip(old, 0, maximum, out=old), out=old)
            del old
        if (s["hair_tone"] or s["hair_depth"] or s["hair_gloss"]) and np.any(seg[cut] == 1):
            weight = _rise(_blur((seg == 1).astype(np.float32), sigma)[cut], 0.47, 0.97) * (
                seg[cut] == 1
            )
            y = cv.cvtColor(target, cv.COLOR_RGB2GRAY).astype(np.float32)
            y /= gain
            # Fade at pure black and put sheen on the brighter strands.
            f = 0.22 + 0.78 * _rise(y, 0.0, 77.0)
            change = -s["hair_depth"] * 32 * (0.45 + 0.55 * f)
            change += s["hair_gloss"] * (33 * _rise(y, 45.0, 188.0) - 6)
            tint = np.array([30.0, 4.0, -25.0], np.float32) * s["hair_tone"]
            delta = weight[..., None] * (change[..., None] + f[..., None] * tint)
            delta *= gain
            delta += target
            target[:] = np.rint(np.clip(delta, 0.0, maximum, out=delta), out=delta)


def apply(img, faces, poses, p):
    """Apply selected face controls and optional image-wide hair/body controls."""
    s = {k: min(hi, max(lo, float(p.get(k, 0)))) * 0.01 for k, (lo, hi) in LIMITS.items()}
    parts = p.get("_parts")
    s["protect_skin"] = bool(p.get("protect_skin", True))
    if parts is not None and parts.shape != img.shape[:2]:
        parts = cv.resize(parts, img.shape[1::-1], interpolation=cv.INTER_NEAREST)
    do_face = len(faces) > 0 and any(s[k] for k in FACE_KEYS)
    do_parts = parts is not None and any(s[k] for k in PART_KEYS)
    if not do_face and not do_parts:
        return img
    result = img.copy()
    if do_face:
        for face in faces:
            _face(result, face, s, parts)
    if do_parts:
        _body_hair(result, s, parts)
    return result
