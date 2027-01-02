"""光颜 — landmark-driven local geometry, in screen coordinates.

Positive control values move tissue *towards* the named effect. The field is a
forward velocity. We integrate its negative for inverse sampling so multiple
nearby edits do not stack as independent resampling passes. No learned
generation or changes to the underlying face/pose detections.
"""

from collections import deque
import math
import cv2
import numpy as np


def _controls(*pairs):
    # Leading + marks an effect that can only be increased.
    return [
        (key.lstrip("+"), name, 0 if key.startswith("+") else -100, 100, 0) for key, name in pairs
    ]


GROUPS = {
    "面部重塑": _controls(
        ("+auto_face", "自动重塑"),
        ("slim", "瘦脸"),
        ("v_face", "V 脸"),
        ("jaw", "收下颌角"),
        ("+double_chin", "减双下巴"),
        ("+chin_fat", "去除赘肉"),
        ("cheekbone", "收颧骨"),
        ("chin", "下巴长度"),
        ("forehead", "额头高度"),
        ("head_size", "小头"),
        ("face_length", "短脸"),
        ("crown", "高颅顶"),
        ("+contour", "流畅脸"),
        ("left_face", "画面左侧收脸"),
        ("right_face", "画面右侧收脸"),
        ("+face_straight", "头部回正"),
    ),
    "眉眼": _controls(
        ("eye_size", "眼睛大小"),
        ("eye_width", "眼睛长度"),
        ("eye_height", "睁眼幅度"),
        ("eye_space", "眼距"),
        ("eye_tilt", "眼尾角度"),
        ("brow_height", "眉毛高度"),
        ("brow_arch", "眉峰"),
        ("brow_length", "眉毛长度"),
        ("iris_size", "眼瞳大小"),
    ),
    "鼻唇": _controls(
        ("nose_slim", "瘦鼻"),
        ("nose_length", "鼻子长度"),
        ("nose_wing", "收鼻翼"),
        ("nose_tip", "小鼻头"),
        ("mouth_width", "嘴巴宽度"),
        ("mouth_height", "嘴巴上移"),
        ("lip_fullness", "丰唇"),
        ("upper_lip", "上唇厚度"),
        ("lower_lip", "下唇厚度"),
        ("+smile", "微笑"),
    ),
    "面部丰盈": _controls(
        ("+plump", "整体丰盈"),
        ("temple_full", "太阳穴"),
        ("cheek_full", "苹果肌"),
        ("hollow_full", "面颊凹陷"),
        ("forehead_full", "额头饱满"),
        ("chin_full", "下巴饱满"),
    ),
    "面部提拉": _controls(
        ("+lift", "整体提拉"),
        ("eye_lift", "眼尾提拉"),
        ("cheek_lift", "苹果肌上提"),
        ("jaw_lift", "下颌线提拉"),
        ("corner_lift", "嘴角提拉"),
    ),
    "自动美体": _controls(
        ("body_slim", "瘦身"),
        ("waist", "细腰"),
        ("shoulder", "肩宽"),
        ("hip", "胯宽"),
        ("arm", "瘦手臂"),
        ("thigh", "瘦大腿"),
        ("calf", "瘦小腿"),
        ("leg_length", "长腿"),
        ("neck_slim", "细脖子"),
    ),
    "姿态优化": _controls(
        ("+posture", "自动体态"),
        ("+level_shoulders", "平衡双肩"),
        ("neck_length", "天鹅颈"),
        ("+straighten", "躯干回正"),
        ("trapezius", "平肩"),
        ("+head_align", "头肩对齐"),
    ),
}
_BODY_GROUPS = {"自动美体", "姿态优化"}
BODY_KEYS = frozenset(k for g, items in GROUPS.items() if g in _BODY_GROUPS for k, *_ in items)
FACE_KEYS = frozenset(k for g, items in GROUPS.items() if g not in _BODY_GROUPS for k, *_ in items)
JAW_IDS = [172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397]
JAW_KEYS = ("double_chin", "chin_fat")


def automatic_jaw(face):
    """Return the same protected polyline for display and rendering, in pixels."""
    f = np.asarray(face, dtype="f")[:, :2]
    points = f[JAW_IDS]
    axis = f[263] - f[33]
    span = math.hypot(*axis)
    if span < 1e-6:
        return points
    c, s = axis / span
    scale = max(np.linalg.norm(f[454] - f[234]), 0.73 * np.linalg.norm(f[10] - f[152]))
    local = (points - f[152]) @ np.float32([[c, -s], [s, c]])
    order = np.argsort(local[:, 0])
    edge = local[order]
    # Protect the estimated contour from a spuriously high detection. Apply
    # the small safety extension only at the discarded automatic points.
    arc = []
    for point in edge:
        while len(arc) >= 2:
            ax, ay = arc[-1] - arc[-2]
            bx, by = point - arc[-1]
            if ax * by < ay * bx:
                break
            arc.pop()
        arc.append(point)
    arc = np.asarray(arc)
    boundary = np.interp(edge[:, 0], arc[:, 0], arc[:, 1])
    offset = np.maximum(0, boundary - edge[:, 1])
    offset += np.minimum(offset, 0.016 * scale)
    points[order] += offset[:, None] * np.float32([-s, c])
    return points


def _smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _lock_background(src, dst, parts, field, start, scale):
    """Keep the original background, extending its edge only INTO vacated pixels.

    Where a contraction reveals a new strip, the inverse field points from the
    old silhouette into the background. Locate the crossing on each such ray
    and sample just beyond it. This avoids copying distant features across the
    edge. Work only on exposed pixels, not a second full-resolution map.
    """
    h, w = parts.shape
    here = parts[start : start + len(dst)]
    background = here == 0
    if np.any(background):
        cv2.copyTo(src[start : start + len(dst)], background.view("uint8"), dst)
        if background.all():
            return
    moved = cv2.remap(parts, field, None, cv2.INTER_NEAREST, borderMode=cv2.BORDER_REPLICATE)
    rows, cols = np.nonzero((moved == 0) & ~background)
    if not len(rows):
        return
    x, y = cols.astype("f"), rows.astype("f") + start
    dx, dy = (field[rows, cols] - np.stack((x, y), axis=1)).T
    length = np.maximum(1, np.hypot(dx, dy))
    inner, outer = np.zeros_like(x), np.ones_like(x)

    def lookup(fraction):
        xx = np.rint(x + fraction * dx).astype(np.int32).clip(0, w - 1)
        yy = np.rint(y + fraction * dy).astype(np.int32).clip(0, h - 1)
        return yy, xx

    for _ in range(6):
        mid = (outer + inner) * 0.5
        bg = parts[lookup(mid)] == 0
        outer[bg] = mid[bg]
        inner[~bg] = mid[~bg]
    # Keep a little texture variation. Do not sample across the far side of
    # a gap between a subject's arm and torso or between adjacent people.
    yy, xx = lookup(np.minimum(1, outer * 1.28 + max(1.0, 0.008 * scale) / length))
    valid = (parts[yy, xx] == 0) & (length > 1.5)
    dst[rows[valid], cols[valid]] = src[yy[valid], xx[valid]]


class _Flow:
    """Bounded, resolution-independent field in a local orthonormal frame."""

    def __init__(self, img, origin, scale, unit_x, bbox, density, parts):
        self.origin = origin
        self.unit_x = unit_x
        self.scale = scale
        h, w = img.shape[:2]
        x1, y1, x2, y2 = bbox
        l, r = max(0, int(x1)), min(w, int(x2) + 1)
        t, b = max(0, int(y1)), min(h, int(y2) + 1)
        self.valid = r - l > 2 and b - t > 2
        if not self.valid:
            return
        self.rect = (l, t, r, b)
        ratio = min(1.0, density / scale, 700 / max(b - t, r - l))
        self.w, self.h = max(2, round((r - l) * ratio)), max(2, round((b - t) * ratio))
        self.mx, self.my = (r - l) / self.w, (b - t) / self.h
        gx = (np.arange(self.w, dtype="f") + 0.5) * self.mx - 0.5 + l
        gy = (np.arange(self.h, dtype="f") + 0.5) * self.my - 0.5 + t
        px = (gx[None, :] - origin[0]) / scale
        py = (gy[:, None] - origin[1]) / scale
        c, s = unit_x
        self.x, self.y = c * px + s * py, -s * px + c * py
        self.u, self.v = np.zeros_like(self.x), np.zeros_like(self.x)
        self.parts = None if parts is None else parts[t:b, l:r]
        self.relight = None
        self.jaw_boost = None

    def project(self, pts):
        c, s = self.unit_x
        return (pts - self.origin) @ np.array([[c, -s], [s, c]], dtype="f") / self.scale

    def brush(self, center, rx, ry, dx=0.0, dy=0.0, zx=0.0, zy=0.0, twist=0.0):
        """Compact C1 elliptical falloff, translation, anisotropic gain and rotation."""
        if not (dx or dy or zx or zy or twist):
            return
        x, y = self.x - center[0], self.y - center[1]
        a = _smooth(1 - (x / rx) ** 2 - (y / ry) ** 2)
        self.u += a * (dx + zx * x - twist * y)
        self.v += a * (dy + zy * y + twist * x)

    def pinch(self, a, b, radius, strength):
        """Squeeze only across the axis of a visible arm/leg. Ease past joints."""
        if not strength:
            return
        d = b - a
        length = math.hypot(*d)
        if length < 0.12:
            return
        c, s = d / length
        x = self.x - (a[0] + b[0]) / 2
        y = self.y - (a[1] + b[1]) / 2
        along, across = x * c + y * s, y * c - x * s
        # A lengthwise plateau tapers off at both ends of a limb.
        t = _smooth((length * 0.5 + radius * 0.55 - np.abs(along)) / (radius * 0.97))
        v = strength * across * t * _smooth(1 - (across / radius) ** 2)
        self.u += s * v
        self.v -= c * v

    def under_chin(self, img, q, amount, edge, volume=0, tone_only=False):
        """Compress a crease and/or the wider submental pad in one inverse warp."""
        tip = edge[JAW_IDS.index(152), 0]
        edge = edge[np.argsort(edge[:, 0])]
        across = self.x - tip
        left, right = tip - edge[0, 0], edge[-1, 0] - tip
        if min(left, right) < 0.085:
            return
        # The hand-placed line is authoritative, even at concave points.
        depth = self.y - np.interp(self.x, edge[:, 0], edge[:, 1]).astype("f")
        span = np.where(across < 0, left, right)
        # Estimate foreshortening from the detection. Pulling one endpoint
        # inward must not change the overall strength on the opposite side.
        original = q[JAW_IDS, 0] - q[152, 0]
        near, far = sorted((-original.min(), original.max()))
        if far < 0.085:
            return
        angle = _smooth((near / far - 0.30) / 0.50)
        strength = max(amount, volume) * angle
        weight = _smooth((1 - np.abs(across) / span) / 0.55)
        # Keep the rise inside the chin even with a short chin or an open mouth.
        weight *= _smooth((self.y - q[17, 1] - 0.022) / 0.070)
        weight *= angle
        # Ease out on cropped edges as well as clothing, hair and background.
        size = (self.w, self.h)
        if self.parts is not None:
            labels = cv2.resize(self.parts, size, interpolation=cv2.INTER_NEAREST)
            skin = ((labels == 2) | (labels == 3)).astype(np.uint8)
            # Do not pull chin skin up when a scarf covers the entire fold.
            below = (np.abs(across) < 0.19) & (depth > 0.010) & (depth < 0.100)
            visible = skin[below]
            if not visible.size:
                return
            visibility = _smooth((float(visible.mean()) - 0.14) / 0.46)
            weight *= visibility
            strength *= visibility
        else:
            skin = np.ones_like(weight, dtype=np.uint8)
        if strength <= 0:
            return
        # The same correction follows the original arc in both modes.
        shadow = self._jaw_tones(img, edge, tip, strength, q[17, 1], tone_only)
        if tone_only:
            return
        border = cv2.copyMakeBorder(skin, 1, 1, 1, 1, cv2.BORDER_CONSTANT)
        inside = cv2.distanceTransform(border, cv2.DIST_L2, 5)[1:-1, 1:-1]
        distance = (inside - 0.8) * min(self.mx, self.my) / self.scale
        # Keep falloff at a hairline independent of the depth of the fold.
        sigma = max(0.65, 0.027 * self.scale / self.mx)
        room = cv2.GaussianBlur(weight * _smooth(distance / 0.096), (0, 0), sigma)
        room *= _smooth(distance / 0.072)

        # Lock the tip and both sides, allowing for rounding and the support
        # of bilinear interpolation when the field is enlarged.
        margin = max(0.002, 1.0 / self.scale)
        kernel = np.ones((3, 3), "uint8")
        safe = cv2.erode(depth, kernel) - margin
        free = _smooth(safe / 0.012)
        # Keep the interpolation footprint inside the upper 13% of a face
        # width, even on a coarse preview grid or a tilted manual contour.
        free *= _smooth((0.130 - cv2.dilate(depth, kernel)) / 0.008)

        # Confine both pulls to the submental area. The fold reaches its
        # peak sooner; the volume control carries the lower part of the pad.
        # Both decay to zero above the neck, with zero slope at each end.
        fold = _smooth((depth - 0.006) / 0.053) * _smooth((0.112 - depth) / 0.056)
        pad = _smooth((depth - 0.010) / 0.064) * _smooth((0.121 - depth) / 0.058)
        crease = 0.034 * amount * fold
        lift = 0.032 * volume * pad
        # A fourth norm keeps the blend smooth where the pulls cross and
        # limits their combined peak to 1.19 times the stronger pull.
        pull = np.sqrt(np.hypot(crease * crease, lift * lift))
        # Keep the contact shadow close to the jaw, allowing a little more
        # compression under it. The shadow itself must never set the cutoff.
        core = _smooth((0.245 - np.abs(across)) / 0.17)
        guard = 0.975 - 0.36 * core * _smooth((depth - 0.030) / 0.056)
        self.v -= pull * room * free * (1 - guard * shadow)

        # Only relax the contact-shadow guard when both controls are high.
        # The unguarded pull already has a safe maximum. Keep the same
        # tip, hair and neck locks and taper before reaching the jaw sides.
        if min(amount, volume) > 0.65:
            boost = _smooth((min(amount, volume) - 0.65) / 0.35)
            middle = _smooth((0.155 - np.abs(across)) / 0.095)
            extra = pull * room * free * guard * shadow
            if np.any(extra * middle):
                self.jaw_boost = extra, middle * free * boost

    def _jaw_tones(self, img, edge, tip, strength, lip, tone_only):
        """Suppress a second highlight locally, without filling the chin shadow."""
        pitch, zero = 320, 28  # samples per face width, index of the contour
        xs = np.linspace(edge[0, 0], edge[-1, 0], pitch + 1, dtype="f")
        d = np.arange(-zero, 44, dtype="f")[:, None] / pitch
        ys = np.interp(xs, edge[:, 0], edge[:, 1]).astype("f") + d
        c, s = self.unit_x
        l, t, r, b = self.rect
        col = self.origin[0] - l + (c * xs - s * ys) * self.scale
        row = self.origin[1] - t + (s * xs + c * ys) * self.scale
        rgb = cv2.remap(img[t:b, l:r], col, row, cv2.INTER_LINEAR).astype("f")
        if img.dtype == np.uint16:
            rgb *= 1 / 257
        skin = (col >= 0) & (col < r - l - 1) & (row >= 0) & (row < b - t - 1)
        if self.parts is not None:
            code = cv2.remap(self.parts, col, row, cv2.INTER_NEAREST)
            skin &= (code == 2) | (code == 3)
        skin = skin.astype("f")

        def smooth_line(values, sigma):
            return cv2.GaussianBlur(values[None], (0, 1), sigma)[0]

        # Average along the jaw to reject pores and noise. The narrower
        # vertical kernel still resolves the first few pixels under the jaw.
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        support = cv2.GaussianBlur(skin, (0, 0), 3.5, sigmaY=0.58)
        tone = cv2.GaussianBlur(gray * skin, (0, 0), 3.5, sigmaY=0.58)
        tone /= np.maximum(0.001, support)
        near = tone[zero:]
        # Stop each profile at the first unreliable skin sample. A collar
        # or gap in the mask is not a second trough.
        visible = np.minimum.accumulate(support[zero:], axis=0)
        valid = np.where(visible > 0.22, near, 255)
        before = np.minimum.accumulate(valid, axis=0)
        # A distant dark collar must not turn a natural rise in the neck
        # into a second highlight. Require the return to shadow nearby.
        after = np.full_like(valid, 255)
        after[:30] = np.minimum.accumulate(valid[29::-1], axis=0)[::-1]
        floor = np.maximum(before, after)
        excess = np.maximum(0, near - floor)
        side = _smooth((visible - 0.22) / 0.40)
        # Detect peaks against both adjacent lows. Use only their excess
        # luminance, never paint over a whole column with sampled neck RGB.
        peaks = _smooth((excess * side - 1.6) / 4.5)
        weight = smooth_line(peaks.max(axis=0), 4)
        span = _smooth((0.33 - np.abs(xs - tip)) / 0.11)
        span *= _smooth(np.minimum(xs - xs[0], xs[-1] - xs) / 0.07)
        z = d[zero:]
        window = _smooth(z / 0.005) * _smooth((0.094 - z) / 0.022)
        window = window * _smooth((ys[zero:] - lip - 0.022) / 0.070)
        window *= span * skin[zero:] * side * _smooth((near - 15) / 20)

        # A secondary highlight can flatten into a ledge where the jaw
        # meets hair. Extend only the evidence of a nearby, shallow peak
        # along the arc. Each column still needs its own delayed falloff.
        ridge = peaks[:18].max(axis=0)
        halo = smooth_line(cv2.dilate(ridge[None], np.ones((1, 49), "u1"))[0], 6)
        # The first 2% of a face width may be all the visible skin.
        # Estimate the floor within 4%, ignoring unsupported samples and
        # limiting how far a dark hair edge can pull the estimate down.
        low = before[13]
        confidence = side[7]
        bottom = smooth_line(low * confidence, 5) / np.maximum(0.001, smooth_line(confidence, 5))
        top = near[0]
        bottom = np.maximum(bottom, top * 0.32)
        drop = np.maximum(0, top - bottom)
        halo *= _smooth((drop - 5) / 21) * smooth_line(confidence, 6)

        # Compare with a straight fall to the first local low. A normal
        # shadow already falling faster than this needs no extension.
        slope = (top - before[9]) / z[9]
        ledge = np.max(near[1:8] - (top - z[1:8] * slope), axis=0)
        halo *= smooth_line(_smooth((ledge - 0.5) / 5), 3)

        # Join the original contour level to the local floor with a
        # gradual roll-off. Feather the correction, never the RGB texture.
        taper = _smooth((0.065 - z) / 0.024)
        baseline = bottom + drop * np.exp(-z / 0.028 - (z / 0.017) ** 2)
        shoulder = np.maximum(0, near - baseline) * taper
        removal = np.maximum(excess * 1.18 * weight, 0.98 * shoulder * halo)
        removal = 0.5 * (removal + cv2.GaussianBlur(removal, (5, 5), 1.05, sigmaY=0.83))
        gain = np.minimum(0.64, removal / np.maximum(near, 14))
        gain *= window * (1 - (1 - strength) ** 2.8)
        xfactor = pitch / (xs[-1] - xs[0])
        if np.any(gain):
            bounds = (float(col.min()), float(row.min()), float(col.max()), float(row.max()))
            self.relight = gain, edge, xfactor, pitch, bounds

        # Use a wide, continuous estimate of actual light falloff to guard
        # the shadow. No dependence on peak location or which side is lit.
        if tone_only:
            return
        count = support[3 : zero - 5].mean(axis=0)
        jaw = (tone * support)[3 : zero - 5].mean(axis=0) / np.maximum(0.001, count)
        fall = jaw - before[24]
        shade = smooth_line(_smooth((fall - 2) / 12) * _smooth(count / 0.55), 30)
        xmap = (self.x - xs[0]) * xfactor
        return cv2.remap(shade[None], xmap, np.zeros_like(xmap), cv2.INTER_LINEAR)

    def _apply_jaw_gain(self, field, warped, excluded):
        """Apply one achromatic gain to the small band in source coordinates."""
        band, edge, xfactor, pitch, bounds = self.relight
        x, y, w, h = cv2.boundingRect(cv2.inRange(field, bounds[:2], bounds[2:]))
        if not w or not h:
            return
        area = np.s_[y : y + h, x : x + w]
        c, s = self.unit_x
        px = (field[area][..., 0] + (self.rect[0] - self.origin[0])) / self.scale
        py = (field[area][..., 1] + (self.rect[1] - self.origin[1])) / self.scale
        a = px * c + py * s
        z = py * c - px * s - np.interp(a, edge[:, 0], edge[:, 1]).astype("f")
        col = (a - edge[0, 0]) * xfactor
        repair = cv2.remap(band, col, z * pitch, cv2.INTER_LINEAR)
        # Preserve the rounded anchor pixels, including on small previews.
        repair *= _smooth(z * self.scale - 1.0)
        if excluded is not None:
            repair[excluded[area]] = 0
        multiplier = 1 - repair
        dtype = cv2.CV_16U if warped.dtype == np.uint16 else cv2.CV_8U
        patch = warped[area]
        for ch in range(3):
            patch[..., ch] = cv2.multiply(patch[..., ch], multiplier, dtype=dtype)

    def _integrate(self, vertical, opacity, gx, gy, horizontal=None):
        """Exponentiate the velocity field on the coarse grid."""
        c, s = self.unit_x
        if horizontal is None:
            horizontal = self.u
        # Conservative bound on combined large edits.
        opacity = opacity / np.sqrt(1 + (horizontal**2 + vertical**2) / (0.16**2))
        u = -(c * horizontal - s * vertical) * opacity * (self.scale / self.mx)
        v = -(s * horizontal + c * vertical) * opacity * (self.scale / self.my)
        peak = max(float(np.max(abs(np.diff(a, axis=n)))) for a in (u, v) for n in (0, 1))
        n = min(7, max(0, math.ceil(math.log2(max(1.0, peak / 0.16)))))
        u, v = u / (1 << n), v / (1 << n)
        for _ in range(n):
            xx, yy = gx + u, gy + v
            u += cv2.remap(u, xx, yy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            v += cv2.remap(v, xx, yy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return u, v

    def _accessory_motion(self, rim, labels, pitch):
        """Estimate one translation per attached detail from adjacent skin only."""
        distance, group = cv2.distanceTransformWithLabels(
            (~rim).astype("uint8"), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_CCOMP
        )
        distance /= pitch
        sample = (labels == 3) & (distance < 0.035)
        ids = group[sample]
        counts = np.bincount(ids, minlength=int(group.max()) + 1)
        blend = _smooth((0.155 - distance) / 0.154) * (counts[group] > 0)

        def adjust(velocity):
            total = np.bincount(ids, weights=velocity[sample], minlength=len(counts))
            mean = (total / np.maximum(1, counts)).astype("f")
            offset = (mean[group] - velocity) * blend
            # Ease into the original motion so neither end kinks the cheek.
            return velocity + cv2.GaussianBlur(offset, (0, 0), 0.028 * pitch)

        return adjust(self.u), adjust(self.v)

    def _cheek_support(self, src, labels, outer, protect_skin):
        """Feather the sampling motion at visible cheek edges, not the pixels."""
        pitch = self.scale / min(self.mx, self.my)
        # Find skin next to the exterior in the original portrait. Ignore
        # segmentation edges with no corresponding change in the image.
        radius = max(2, round(0.022 * pitch))
        kernel = np.ones((2 * radius + 1,) * 2, np.uint8)
        border = (outer > 0) & (outer <= 2)
        border &= cv2.dilate((labels == 3).astype("uint8"), kernel) > 0
        if not np.any(border):
            return
        thumb = cv2.resize(src, (self.w, self.h), interpolation=cv2.INTER_AREA)
        span = cv2.morphologyEx(thumb, cv2.MORPH_GRADIENT, kernel).max(axis=2)
        unit = 257 if src.dtype == np.uint16 else 1
        border &= span > 6 * unit
        if not np.any(border):
            return

        # Follow narrow bright or dark features attached to this boundary.
        # A hoop earring can be entirely absent from the segmentation. Fading
        # the motion halfway through it stretches the hoop into a streak.
        lum = cv2.cvtColor(thumb, cv2.COLOR_RGB2GRAY)
        narrow = np.maximum(
            cv2.morphologyEx(lum, cv2.MORPH_BLACKHAT, kernel),
            cv2.morphologyEx(lum, cv2.MORPH_TOPHAT, kernel),
        )
        detail = (narrow > 16 * unit) & (outer > 0) & (outer < 0.09 * pitch)
        count, ids = cv2.connectedComponents(cv2.dilate(detail.astype("uint8"), None))
        linked = np.zeros(count, bool)
        linked[ids[border]] = True
        # A long line extending out of the search band may belong to the
        # backdrop. Only carry details contained within the band.
        linked[ids[outer >= 0.09 * pitch]] = False
        linked[0] = False
        rim = linked[ids]

        # Allow for uncertainty in the segmentation, then taper to zero
        # BEFORE integrating the flow. This retains a single continuous edge
        # even when the requested displacement is wider than the feather.
        outside = (labels == 0) & ~rim
        distance = cv2.distanceTransform(outside.astype("uint8"), cv2.DIST_L2, 5)
        distance = cv2.GaussianBlur(distance, (0, 0), 1.4) / pitch
        fade = _smooth((0.042 - distance) / 0.022)
        nearby = cv2.distanceTransform((~(border | rim)).astype("uint8"), cv2.DIST_L2, 5)
        # Blend with the unmodified solution only on the inside. On the
        # background side the field must reach zero and stay there.
        support = _smooth((0.105 - nearby / pitch) / 0.045)
        interior = cv2.distanceTransform((labels != 0).astype("uint8"), cv2.DIST_L2, 5)
        if protect_skin and np.any(rim):
            u, v = self._accessory_motion(rim, labels, pitch)
            weight = _smooth((0.21 - interior / pitch) / 0.095)
        else:
            u, v = self.u, self.v
            weight = _smooth((0.105 - interior / pitch) / 0.045)
        return support, fade, weight, u, v

    def commit(self, img, protect_bg, chin_only=False, cheeks=False, protect_skin=True):
        """Inverse-warp just the ROI in strips."""
        if self.relight is None and not (np.any(self.u) or np.any(self.v)):
            return img
        l, t, r, b = self.rect
        h, w = img.shape[:2]
        # Fade near the ROI border unless the crop is the actual frame edge.
        gx, gy = np.meshgrid(np.arange(self.w, dtype="f"), np.arange(self.h, dtype="f"))
        pad = 0.13 * self.scale
        opacity = np.ones_like(gx)
        if l > 0:
            opacity *= _smooth(gx * self.mx / pad)
        if r < w:
            opacity *= _smooth((self.w - 1 - gx) * self.mx / pad)
        if t > 0:
            opacity *= _smooth(gy * self.my / pad)
        if b < h:
            opacity *= _smooth((self.h - 1 - gy) * self.my / pad)
        correction = None
        if self.parts is not None:
            # Include a narrow ring outside the silhouette so the foreground
            # can move inwards without leaving a second outline behind.
            m = cv2.resize(self.parts, (self.w, self.h), interpolation=cv2.INTER_NEAREST)
            if np.any(m):
                outer = cv2.distanceTransform((m == 0).astype("uint8"), cv2.DIST_L2, 3)
                opacity *= _smooth(1.25 - outer * min(self.mx, self.my) / (0.16 * self.scale))
                if protect_bg and cheeks:
                    correction = self._cheek_support(img[t:b, l:r], m, outer, protect_skin)
        u, v = self._integrate(self.v, opacity, gx, gy)
        support = None
        if correction is not None:
            # Restrict the change to the silhouette. The integration step
            # count depends on the maximum gradient anywhere in the field.
            support, fade, weight, horizontal, vertical = correction
            edge_u, edge_v = self._integrate(vertical, opacity * fade, gx, gy, horizontal)
            u += weight * (edge_u - u)
            v += weight * (edge_v - v)
        if self.jaw_boost is not None:
            # The integration step count depends on the global peak. Blend
            # the two maps locally so a stronger center cannot shift either
            # side by changing its step count. Sample the image only once.
            extra, weight = self.jaw_boost
            du, dv = self._integrate(self.v - extra, opacity, gx, gy)
            u += weight * (du - u)
            v += weight * (dv - v)
        # A remap reads at most its vertical displacement plus the cubic
        # kernel radius away. Delay writes by that distance, instead of keeping
        # a second full-resolution copy of the entire portrait or body ROI.
        src = img[t:b, l:r]
        rh, rw = src.shape[:2]
        off = np.stack([u * self.mx, v * self.my], axis=-1)
        margin = math.ceil(float(np.max(abs(off[..., 1])))) + 4
        pending = deque()
        rows = max(1, min(256, 420000 // rw))
        col = np.arange(rw, dtype="f")[None, :]
        for j in range(0, rh, rows):
            last = min(j + rows, rh)
            row = np.arange(j, last, dtype="f")[:, None]
            transform = np.array(
                [
                    [1 / self.mx, 0, 0.5 / self.mx - 0.5],
                    [0, 1 / self.my, (j + 0.5) / self.my - 0.5],
                ],
                "f",
            )
            flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
            field = cv2.warpAffine(
                off, transform, (rw, last - j), flags=flags, borderMode=cv2.BORDER_REPLICATE
            )
            field[:, :, 0] += col
            field[:, :, 1] += row
            warped = cv2.remap(src, field, None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
            if chin_only or self.relight is not None:
                excluded = None
                if self.parts is not None:
                    codes = cv2.remap(self.parts, field, None, cv2.INTER_NEAREST)
                    excluded = (codes != 2) & (codes != 3)
                    if chin_only:
                        # Keep non-skin pixels exact even at full resolution, where
                        # interpolation of the small flow grid can cross a label edge.
                        here = self.parts[j:last]
                        excluded |= (here != 2) & (here != 3)
                        cv2.copyTo(src[j:last], excluded.view("uint8"), warped)
                if self.relight is not None:
                    self._apply_jaw_gain(field, warped, excluded)
            if self.parts is not None and protect_bg and not chin_only:
                alpha = None
                if support is not None:
                    alpha = cv2.warpAffine(
                        support, transform, (rw, last - j), flags=flags, borderMode=cv2.BORDER_REPLICATE
                    )
                # Retain the single cubic sample along the cheek. The hard
                # lock remains active on unrelated contours.
                locked = warped.copy() if alpha is not None and np.any(alpha) else warped
                _lock_background(src, locked, self.parts, field, j, self.scale)
                if locked is not warped:
                    cv2.copyTo(locked, (alpha == 0).view("uint8"), warped)
                    mix = (alpha > 0) & (alpha < 1)
                    a = alpha[mix, None]
                    warped[mix] = np.rint(warped[mix] * a + locked[mix] * (1 - a))
            pending.append((j, last, warped))
            while pending and (last == rh or pending[0][1] <= last - margin):
                first, stop, pixels = pending.popleft()
                src[first:stop] = pixels
        return img


def _face(img, f, a, parts, jaw_points=None):
    if len(f) < 468 or not np.isfinite(f).all():
        return
    f = np.asarray(f, "f")[:, :2]
    ex = f[263] - f[33]
    span = math.hypot(*ex)
    scale = max(
        float(np.linalg.norm(f[454] - f[234])), float(np.linalg.norm(f[10] - f[152])) * 0.73
    )
    if span < 6 or scale < 20 or scale > 3 * max(img.shape):
        return
    ex = ex / span
    origin = (f[10] + f[152]) * 0.5
    x, y = origin
    # Extra upper margin covers hair and scalp for the crown / head controls.
    R = scale * 1.52
    flow = _Flow(img, origin, scale, ex, (x - R, y - R, x + R, y + R), 226, parts)
    if not flow.valid:
        return
    q = flow.project(f)
    if any(a[k] for k in JAW_KEYS):
        # A manual contour changes only this boundary, never the pose, pivot
        # or other face edits. Do not repair concavity in a hand-placed line.
        if jaw_points is not None:
            jaw_points = np.asarray(jaw_points, dtype="f")
            if jaw_points.shape != (len(JAW_IDS), 2) or not np.isfinite(jaw_points).all():
                jaw_points = None
        edge = automatic_jaw(f) if jaw_points is None else jaw_points
        flow.under_chin(
            img, q, a["double_chin"], flow.project(edge), a["chin_fat"], a["jaw_tone_only"]
        )
    brush = flow.brush
    auto, plump, lift = a["auto_face"], a["plump"], a["lift"]
    angle = math.atan2(ex[1], ex[0])
    # Never attempt a large rotation from an upside-down/sideways detection.
    if abs(angle) < 0.75:
        brush(
            (0, -0.10), 0.89, 1.24, twist=-0.65 * np.clip(angle, -0.135, 0.135) * a["face_straight"]
        )
    size = -0.115 * a["head_size"]
    brush((0, -0.10), 1.13, 1.35, zx=size, zy=size)
    brush(q[10] - (0, 0.20), 0.68, 0.47, dy=-0.085 * a["crown"])
    brush(q[10], 0.49, 0.35, dy=-0.067 * a["forehead"])
    brush(q[152], 0.29, 0.27, dy=0.066 * a["chin"])
    brush((0, 0.37), 0.65, 0.56, dy=-0.060 * a["face_length"])
    forehead = a["forehead_full"] + 0.45 * plump
    brush(q[10] + (0, 0.12), 0.48, 0.29, dy=-0.03 * forehead, zx=0.07 * forehead)
    chin = a["chin_full"] + 0.25 * plump
    brush(q[152] - (0, 0.06), 0.26, 0.21, zx=0.14 * chin, zy=0.09 * chin)
    # User's left/right correspond to what is seen on the screen.
    for sign, ids in (
        (-1, (127, 234, 132, 172, 150, 33, 133, 105, 70, 61, 98, 50, 468)),
        (1, (356, 454, 361, 397, 379, 263, 362, 334, 300, 291, 327, 280, 473)),
    ):
        temple, cheek, mid, jaw, low, outer, inner, brow, tail, lip, wing, apple, iris = ids
        side = a["left_face"] if sign < 0 else a["right_face"]
        # Scale the contour response down on the foreshortened side.
        ratio = float(np.clip(abs(q[cheek, 0] - q[1, 0]) / 0.42, 0.25, 1.0))
        thin = a["slim"] + 0.34 * auto + side
        vface = a["v_face"] + 0.16 * auto
        brush((q[mid] + q[jaw]) / 2, 0.34, 0.40, dx=-sign * 0.058 * thin * ratio)
        brush(q[jaw], 0.26, 0.24, dx=-sign * 0.052 * a["jaw"] * ratio)
        brush(q[cheek], 0.24, 0.24, dx=-sign * 0.042 * a["cheekbone"] * ratio)
        brush(q[low], 0.26, 0.27, dx=-sign * 0.044 * vface * ratio, dy=-0.008 * vface)
        # Smooth departures from a local quadratic contour instead of forcing
        # the two sides of the face to look identical.
        curve = a["contour"] + 0.36 * auto
        if curve:
            row = (
                [162, 127, 234, 93, 132, 58, 172, 136, 150, 149, 176]
                if sign < 0
                else [389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400]
            )
            for i in range(2, len(row) - 2):
                k = q[row[i]]
                delta = (q[row[i - 2]] + q[row[i + 2]]) / 2 - k
                brush(
                    k,
                    0.14,
                    0.14,
                    dx=float(delta[0]) * 0.42 * curve,
                    dy=float(delta[1]) * 0.28 * curve,
                )
        blow = a["temple_full"] + 0.50 * plump
        brush(q[temple] - (0, 0.055), 0.23, 0.23, dx=sign * 0.040 * blow * ratio)
        fullness = a["cheek_full"] + 0.50 * plump
        brush(
            q[apple], 0.23, 0.20, dx=sign * 0.014 * fullness, zx=0.14 * fullness, zy=0.12 * fullness
        )
        brush(q[mid], 0.20, 0.17, dx=sign * 0.032 * (a["hollow_full"] + 0.42 * plump) * ratio)
        pulled = a["jaw_lift"] + 0.63 * lift + 0.10 * auto
        brush((q[jaw] + q[low]) / 2, 0.30, 0.30, dy=-0.049 * pulled, dx=-sign * 0.012 * pulled)
        pulled = a["cheek_lift"] + 0.53 * lift + 0.12 * auto
        brush((q[apple] + q[mid]) / 2, 0.25, 0.24, dx=sign * 0.019 * pulled, dy=-0.042 * pulled)
        eye = (q[outer] + q[inner]) / 2
        ew = float(np.clip(np.linalg.norm(q[outer] - q[inner]), 0.11, 0.26))
        mag = 0.205 * (a["eye_size"] + 0.19 * auto)
        brush(
            eye,
            1.03 * ew,
            0.72 * ew,
            dx=sign * 0.03 * a["eye_space"],
            zx=mag + 0.22 * a["eye_width"],
            zy=mag + 0.34 * a["eye_height"],
            twist=-sign * 0.24 * a["eye_tilt"],
        )
        brush(q[outer], ew * 0.75, ew * 0.65, dy=-0.025 * (a["eye_lift"] + 0.36 * lift))
        if iris < len(q):
            gain = 0.20 * a["iris_size"]
            brush(q[iris], ew * 0.36, ew * 0.36, zx=gain, zy=gain)
        brush(q[brow], 0.215, 0.126, dy=-0.038 * a["brow_height"])
        brush(q[brow], 0.092, 0.10, dy=-0.024 * a["brow_arch"])
        brush(q[tail], 0.14, 0.13, dx=sign * 0.035 * a["brow_length"])
        brush(q[wing], 0.085, 0.11, dx=-sign * 0.026 * a["nose_wing"])
        brush(
            q[lip],
            0.128,
            0.125,
            dx=sign * 0.020 * a["smile"],
            dy=-0.031 * a["smile"] - 0.022 * (a["corner_lift"] + 0.36 * lift),
        )
    brush((q[6] + q[2]) / 2, 0.20, 0.25, zx=-0.23 * (a["nose_slim"] + 0.12 * auto))
    brush(q[2], 0.16, 0.18, dy=0.036 * a["nose_length"])
    tip = -0.23 * a["nose_tip"]
    brush(q[1], 0.092, 0.093, zx=tip, zy=tip)
    mouth = (q[13] + q[14]) / 2
    brush(
        mouth,
        0.345,
        0.20,
        zx=0.24 * a["mouth_width"],
        dy=-0.035 * a["mouth_height"],
        zy=0.34 * a["lip_fullness"],
    )
    brush(q[0], 0.16, 0.064, dy=-0.017 * a["upper_lip"])
    brush(q[17], 0.16, 0.064, dy=0.017 * a["lower_lip"])
    chin_only = not any(a[k] for k in FACE_KEYS if k not in JAW_KEYS)
    cheeks = any(
        a[k] for k in (
            "auto_face", "slim", "v_face", "jaw", "contour", "cheekbone",
            "left_face", "right_face", "lift", "jaw_lift", "cheek_lift",
        )
    )
    flow.commit(img, a["protect_bg"], chin_only, cheeks, a["protect_skin"])


def _body(img, pose, a, parts):
    """Pose tools work in the image plane. Skip occluded or missing limb pairs."""
    pose = np.asarray(pose, "f")
    if pose.shape != (33, 4):
        return
    ok = np.isfinite(pose).all(axis=1) & (pose[:, 2] >= 0.48) & (pose[:, 3] >= 0.5)
    pts = pose[:, :2]
    h, w = img.shape[:2]
    ok &= (
        (pts[:, 0] > -0.06 * w)
        & (pts[:, 0] < 1.06 * w)
        & (pts[:, 1] > -0.06 * h)
        & (pts[:, 1] < 1.06 * h)
    )
    if not (ok[11] and ok[12]):
        return
    origin = (pts[11] + pts[12]) / 2
    scale = math.hypot(*(pts[11] - pts[12]))
    if scale < 20 or scale > 1.6 * max(img.shape):
        return
    x0, y0 = pts[ok].min(axis=0)
    x1, y1 = pts[ok].max(axis=0)
    b = (x0 - 1.11 * scale, y0 - 1.13 * scale, x1 + 1.11 * scale, y1 + 0.84 * scale)
    flow = _Flow(img, origin, scale, (1.0, 0.0), b, 132, parts)
    if not flow.valid:
        return
    q = flow.project(pts)
    # Shoulder span is the unit of length for all body controls.
    base = a["body_slim"]
    auto = a["posture"]
    shoulders = q[11] - q[12]
    front = abs(float(shoulders[0])) > 0.65
    has_hips = ok[23] and ok[24] and np.mean(q[23:25, 1]) > 0.45
    brush = flow.brush
    sides = ((11, 13, 15, 23, 25, 27), (12, 14, 16, 24, 26, 28))
    if has_hips:
        hip = (q[23] + q[24]) / 2
        if front:
            lateral = np.clip(hip[0], -0.18, 0.18)
            k = a["straighten"] + 0.52 * auto
            # Smooth parallel translation (head plus shoulders), anchored at hips.
            x = flow.x - hip[0] * np.clip(flow.y / hip[1], 0, 1)
            envelope = _smooth(1 - (x / 1.26) ** 2) * _smooth((hip[1] - flow.y) / hip[1])
            flow.u += 0.68 * lateral * k * envelope
            brush(hip, 0.89, 0.54, zx=0.16 * a["hip"] - 0.09 * base)
        if a["leg_length"]:
            # Lengthen projected vertical legs only. Never extrapolate ankles
            # from a seated subject or from a head-and-shoulders portrait.
            standing = [
                q[ank]
                for _, _, _, k, knee, ank in sides
                if ok[ank]
                and ok[knee]
                and q[ank, 1] > q[knee, 1] + 0.28
                and q[knee, 1] > q[k, 1] + 0.28
            ]
            if standing:
                ankle = np.mean(standing, axis=0)
                reach = ankle[1] - hip[1]
                width = max(0.95, max(abs(t[0] - ankle[0]) for t in standing) + 0.60)
                mix = np.clip((flow.y - hip[1]) / reach, 0, 1)
                axis = hip[0] * (1 - mix) + ankle[0] * mix
                strength = _smooth(1 - ((flow.x - axis) / (width * 1.35)) ** 2)
                # Endpoints ease off beyond the body. Prefer lifting the waist
                # if the feet are already very close to the crop.
                floor = float(np.clip((h - y1) / scale, 0, 0.3) / 0.3)
                amount = (mix - (1 - 0.58 * floor)) * min(0.19, 0.092 * reach)
                envelope = _smooth((flow.y + 0.12) / hip[1]) * _smooth(
                    (ankle[1] + 0.56 - flow.y) / 0.58
                )
                flow.v += strength * amount * envelope * a["leg_length"]
    for sh, elbow, wrist, pel, knee, ank in sides:
        sign = 1 if q[sh, 0] > 0 else -1
        if front:
            k = a["level_shoulders"] + 0.66 * auto
            dy = -0.72 * float(np.clip(q[sh, 1], -0.15, 0.15)) * k
            brush(q[sh], 0.51, 0.51, dx=sign * 0.065 * a["shoulder"], dy=dy)
            # Pull the lateral shoulder up and soften the inner trapezius slope.
            k = a["trapezius"] + 0.23 * auto
            brush(q[sh] + (0, -0.07), 0.33, 0.29, dy=-0.048 * k)
            brush(q[sh] * 0.51 - (0, 0.10), 0.19, 0.20, dy=0.034 * k)
        if ok[pel] and q[pel, 1] > 0.45:
            # A local inward push on each side avoids changing the centre of
            # loose clothing. Partial torso detection can still use one side.
            waist = 0.34 * q[sh] + 0.66 * q[pel]
            waist[0] += sign * 0.045
            brush(waist, 0.36, 0.51, dx=-sign * (0.09 * a["waist"] + 0.064 * base))
            brush(0.63 * q[sh] + 0.37 * q[pel], 0.33, 0.44, dx=-sign * 0.038 * base)
        if ok[elbow]:
            flow.pinch(q[sh], q[elbow], 0.25, 0.285 * a["arm"] + 0.12 * base)
            if ok[wrist]:
                flow.pinch(q[elbow], q[wrist], 0.20, 0.195 * a["arm"] + 0.08 * base)
        if ok[pel] and ok[knee]:
            flow.pinch(q[pel], q[knee], 0.34, 0.245 * a["thigh"] + 0.13 * base)
        if ok[knee] and ok[ank]:
            flow.pinch(q[knee], q[ank], 0.26, 0.225 * a["calf"] + 0.10 * base)
    if front and ok[0] and q[0, 1] < -0.16:
        head = (q[7] + q[8]) / 2 if ok[7] and ok[8] else q[0]
        if head[1] < -0.15:
            middle = head * 0.46
            brush(middle, 0.30, 0.26, zx=-0.19 * a["neck_slim"])
            align = -0.58 * np.clip(head[0], -0.18, 0.18) * (a["head_align"] + 0.39 * auto)
            length = -0.072 * (a["neck_length"] + 0.26 * auto)
            # A flat inner plateau translates the whole head rigidly and
            # leaves the eyes, nose, and mouth at the same relative spacing.
            influence = _smooth(1.38 - ((flow.x - head[0]) / 0.64) ** 2)
            influence *= _smooth((0.02 - flow.y) / max(0.18, -0.85 * head[1]))
            influence *= _smooth((flow.y - head[1] + 0.95) / 0.4)
            flow.u += align * influence
            flow.v += length * influence
    flow.commit(img, a["protect_bg"])


def apply(img, faces, poses, p):
    """Keep RGB uint8 or uint16 depth. Landmarks are in pixels, never normalized."""
    use_face = len(faces) and any(p.get(k, 0) for k in FACE_KEYS)
    use_body = len(poses) and any(p.get(k, 0) for k in BODY_KEYS)
    if not (use_face or use_body):
        return img
    a = {
        key: min(hi, max(lo, float(p.get(key, 0)))) * 0.01
        for group in GROUPS.values()
        for key, _, lo, hi, _ in group
    }
    parts = p.get("_parts")
    a["jaw_tone_only"] = bool(p.get("jaw_tone_only", False))
    a["protect_bg"] = bool(p.get("protect_bg", True))
    a["protect_skin"] = bool(p.get("protect_skin", True))
    if parts is not None and parts.shape != img.shape[:2]:
        parts = cv2.resize(parts, img.shape[1::-1], interpolation=cv2.INTER_NEAREST)
    result = img.copy()
    # Face details before posture — moving the head first would invalidate
    # sub-pixel positioning of the eyes and lips.
    if use_face:
        jaws = p.get("_jaws", ())
        for i, f in enumerate(faces):
            _face(result, f, a, parts, jaws[i] if i < len(jaws) else None)
    if use_body:
        for pose in poses:
            _body(result, pose, a, parts)
    return result
