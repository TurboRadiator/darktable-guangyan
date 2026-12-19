"""Guangyan render pipeline. Only rendered copies are ever written."""

from pathlib import Path
import io, os, tempfile, json, errno, shutil
from PIL import Image, ImageCms, ImageOps
import cv2 as cv
import numpy as np
import geometry, skin, filters, layout, collage

cv.setNumThreads(3)
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
NATURAL = dict(
    smooth=26,
    even_skin=21,
    matte=12,
    blemish=19,
    wrinkle=22,
    dark_circle=18,
    face_light=9,
    bright_eyes=16,
    whiten=8,
    auto_face=16,
    lift=10,
    plump=6,
)
PRESETS = {
    "自然精修": NATURAL,
    "原生肌理": dict(
        smooth=15, even_skin=15, texture=11, matte=20, blemish=25, de_red=14, wrinkle=12
    ),
    "水光透亮": dict(
        smooth=32,
        whiten=20,
        even_skin=27,
        gloss=28,
        face_light=20,
        cheek_light=22,
        highlight=18,
        rosy=16,
    ),
    "柔和淡纹": dict(
        smooth=17,
        wrinkle=38,
        crow_feet=26,
        folds=22,
        forehead_lines=21,
        eye_bags=23,
        plump=13,
        lift=15,
    ),
    "立体轮廓": dict(
        auto_face=28,
        slim=17,
        contour=22,
        jaw_lift=20,
        eye_lift=13,
        sculpt=19,
        plump=16,
        nose_shade=10,
    ),
    "舒展体态": dict(posture=42, body_slim=19, waist=15, neck_length=14, arm=15, leg_length=14),
    "清透日常": dict(
        **NATURAL,
        blush=19,
        lip=27,
        gloss=16,
        liner=15,
        shadow=11,
        brows=14,
        teeth=12,
        look=3,
        strength=40,
    ),
    "暖杏妆": dict(
        **NATURAL,
        blush=34,
        blush_tone=32,
        lip=38,
        lip_tone=30,
        liner=18,
        shadow=16,
        look=2,
        strength=45,
    ),
    "冷莓妆": dict(
        **NATURAL, blush=25, blush_tone=-45, lip=46, lip_tone=-50, brows=15, liner=24, skin_temp=-15
    ),
    "逆光补救": dict(
        auto_light=35, subject_light=22, face_light=16, highlights=-22, shadows=20, brilliance=16
    ),
    "黄昏胶片": dict(look=4, strength=73, grain=16, vignette=14, halation=15),
    "直闪人像": dict(flash=38, bg_dim=27, matte=16, bright_eyes=16, wrinkle=15, subject_light=6),
}
TOOLS = [
    "浏览与平移",
    "消除笔",
    "局部磨皮",
    "马赛克",
    "提亮笔",
    "压暗笔",
    "手动推脸",
    "局部放大",
    "局部收缩",
    "涂鸦",
    "还原笔",
]


def read(path):
    with Image.open(path) as raw:
        src = ImageOps.exif_transpose(raw)
        profile = src.info.get("icc_profile")
        rgb = src.convert("RGB")
        if profile:
            icc = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            rgb = ImageCms.profileToProfile(rgb, icc, SRGB, outputMode="RGB")
        return np.array(rgb)


def brush(frame, original, strokes):
    if not strokes:
        return frame
    out = frame.copy()
    h, w = frame.shape[:2]
    for tool, size, amount, points, *extra in strokes:
        coords = np.rint(np.float32(points) * [w - 1, h - 1]).astype("int32")
        r = max(2, int(min(w, h) * size / 1000))
        left, top = np.maximum(coords.min(0) - r * 3, 0)
        right, bottom = np.minimum(coords.max(0) + r * 3 + 1, [w, h])
        pts = coords - [left, top]
        patch = out[top:bottom, left:right]
        ph, pw = patch.shape[:2]
        t = amount * 0.01
        if tool in (6, 7, 8):
            # One smooth inverse warp per stroke, with fixed ROI edges.
            start = pts[0]
            d = pts[-1] - start
            limit = r * 0.67
            d = d * min(1.0, limit / max(1, np.linalg.norm(d)))
            centre = start + d * 0.45 if tool == 6 else start
            y, x = np.mgrid[:ph, :pw].astype("f")
            dx = x - centre[0]
            dy = y - centre[1]
            k = (np.maximum(0, 1 - (dx * dx + dy * dy) / (r * r)) ** 2 * t).astype("f")
            if tool == 6:
                x -= k * d[0]
                y -= k * d[1]
            else:
                k *= 0.48 if tool == 7 else -0.48
                x -= k * dx
                y -= k * dy
            patch[:] = cv.remap(patch, x, y, cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101)
            continue
        mask = np.zeros((ph, pw), np.uint8)
        cv.polylines(mask, [pts.astype(np.int32)], False, 255, r * 2, cv.LINE_AA)
        cv.circle(mask, tuple(pts[0]), r, 255, -1, cv.LINE_AA)
        if tool == 1:
            # Telea inpainting is for small blemishes, not object generation.
            effect = cv.inpaint(patch, mask, min(7, max(2, r // 4)), cv.INPAINT_TELEA)
        elif tool == 2:
            effect = cv.bilateralFilter(patch, 13, 35, 7)
        elif tool == 3:
            effect = cv.resize(
                cv.resize(
                    patch,
                    (max(1, pw // max(3, r // 2)), max(1, ph // max(3, r // 2))),
                    interpolation=cv.INTER_AREA,
                ),
                (pw, ph),
                interpolation=cv.INTER_NEAREST,
            )
        elif tool in (4, 5):
            effect = cv.LUT(
                patch,
                np.clip(np.arange(256) * (1.32 if tool == 4 else 0.75), 0, 255).astype("uint8"),
            )
        elif tool == 9:
            effect = np.full_like(patch, extra[0] if extra else [254, 248, 241])
        elif tool == 10:
            effect = original[top:bottom, left:right]
        else:
            continue
        a = cv.GaussianBlur(mask, (0, 0), max(0.5, r * (0.06 if tool in (1, 9) else 0.22))).astype(
            "f"
        )[:, :, None] * (t / 255)
        patch[:] = np.rint(patch * (1 - a) + effect * a).astype("uint8")
    return out


def render(rgb, analysis, settings):
    p = dict(settings)
    faces, poses, p["_parts"] = analysis.for_image(rgb, p.get("target", 0))
    image = layout.prepare(rgb, p)
    image = skin.apply(image, faces, poses, p)
    # Part-specific edits use the same coordinates as the landmark detector.
    if any(p.get(k) for k in filters.PART_KEYS):
        image = filters.apply(
            image, {k: p.pop(k, 0) for k in filters.PART_KEYS} | {"_parts": p["_parts"]}
        )
    image = geometry.apply(image, faces, poses, p)
    image = filters.apply(image, p)
    image = brush(image, rgb, p.get("strokes"))
    return np.ascontiguousarray(collage.apply(layout.apply(image, p), p))


def save_copy(image, source):
    source = Path(source)
    stem = source.stem
    while len(os.fsencode(stem)) > 200:
        stem = stem[:-1]
    # Link only a fully written file, without replacing anything (including symlinks).
    with tempfile.NamedTemporaryFile(dir=source.parent, suffix=".part") as f:
        Image.fromarray(image).save(f, format="PNG", icc_profile=SRGB.tobytes(), compress_level=3)
        f.flush()
        for i in range(1, 10000):
            path = source.with_name(stem + "-光颜" + ("" if i == 1 else f"-{i}") + ".png")
            try:
                os.link(f.name, path)
            except FileExistsError:
                continue
            except OSError as exc:
                # Removable FAT/exFAT media may lack hard links. Reserve an
                # exclusive destination instead of replacing any existing path.
                if exc.errno not in (errno.EPERM, errno.ENOSYS, errno.EOPNOTSUPP, errno.EXDEV):
                    raise
                try:
                    dest = path.open("xb")
                except FileExistsError:
                    continue
                try:
                    with dest:
                        f.seek(0)
                        shutil.copyfileobj(f, dest, length=1024 * 1024)
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
            return path
    raise FileExistsError("请清理重名副本")


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as t:
        json.dump(data, t, ensure_ascii=False, allow_nan=False)
    os.replace(t.name, path)
