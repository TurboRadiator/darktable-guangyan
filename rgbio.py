"""Lossless RGB16 decoding. Use Pillow for headers only, LittleCMS for colour."""

import ctypes as C
from functools import lru_cache
import io
import os
import sys

import cv2 as cv
import numpy as np
from PIL import Image, ImageCms

SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def to8(rgb):
    if rgb.dtype == np.uint8:
        return rgb
    if rgb.dtype != np.uint16:
        raise ValueError("需要 8 位或 16 位 RGB")
    # Avoid uint16 addition overflow and full-size float temporaries.
    return _TO8[rgb]


_TO8 = np.rint(np.arange(65536, dtype=np.float64) / 257).astype("u1")


@lru_cache(maxsize=1)
def _cms():
    library = "liblcms2.so.2"
    if sys.platform in ("darwin", "win32"):
        from native.runtime import lcms_library

        library = lcms_library()
    lib = C.CDLL(library)
    ptr, u32 = C.c_void_p, C.c_uint32
    for name, result, args in (
        ("cmsOpenProfileFromMem", ptr, [ptr, u32]),
        ("cmsCloseProfile", C.c_int, [ptr]),
        ("cmsCreateTransform", ptr, [ptr, u32, ptr, u32, u32, u32]),
        ("cmsDoTransform", None, [ptr, ptr, ptr, u32]),
        ("cmsDeleteTransform", None, [ptr]),
    ):
        func = getattr(lib, name)
        func.argtypes, func.restype = args, result
    return lib


def convert16(rgb, profile):
    """Transform contiguous native-endian RGB16 with relative colorimetry."""
    if rgb.dtype != np.uint16 or rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("ICC 输入需要 RGB16")
    rgb = np.ascontiguousarray(rgb)
    target = np.empty_like(rgb)
    cms = _cms()
    src = cms.cmsOpenProfileFromMem(profile, len(profile))
    dst = cms.cmsOpenProfileFromMem(SRGB, len(SRGB))
    transform = None
    try:
        if not src or not dst:
            raise ValueError("无法读取嵌入的 ICC 配置")
        rgb16 = (4 << 16) | (3 << 3) | 2  # lcms2.h TYPE_RGB_16
        transform = cms.cmsCreateTransform(src, rgb16, dst, rgb16, 1, 0)
        if not transform:
            raise ValueError("不支持此 ICC 到 sRGB 的转换")
        cms.cmsDoTransform(transform, rgb.ctypes.data, target.ctypes.data, rgb.size // 3)
        return target
    finally:
        if transform:
            cms.cmsDeleteTransform(transform)
        if src:
            cms.cmsCloseProfile(src)
        if dst:
            cms.cmsCloseProfile(dst)


def _orient(x, code):
    if code in (5, 6, 7, 8):
        x = x.swapaxes(0, 1)
    if code in (2, 3, 6, 7):
        x = x[:, ::-1]
    if code in (3, 4, 7, 8):
        x = x[::-1]
    return np.ascontiguousarray(x)


def decode_bgr(path):
    if os.name == "nt":
        # cv.imread uses a narrow filename on some Windows builds.
        with open(path, "rb") as stream:
            return cv.imdecode(np.frombuffer(stream.read(), dtype="u1"), cv.IMREAD_UNCHANGED)
    return cv.imread(os.fspath(path), cv.IMREAD_UNCHANGED)


def read_with_profile(path, depth=None, alpha=False):
    """Return straight RGB(A) and its sRGB ICC. Keep native depth by default."""
    if depth not in (None, 8, 16):
        raise ValueError("位深应为 8 或 16")
    with Image.open(path) as header:
        profile = header.info.get("icc_profile")
        # OpenCV's TIFF decoder already normalizes TIFF orientation.
        code = 1
        if header.format != "TIFF" and "exif" in header.info:
            tags = Image.Exif()
            tags.load(header.info["exif"])
            code = tags.get(274, 1)
    bgr = decode_bgr(path)
    if bgr is None or bgr.dtype not in (np.uint8, np.uint16):
        raise ValueError("无法无损读取 8/16 位图像")
    if depth is None:
        depth = bgr.itemsize * 8
    mask = bgr[:, :, 3].copy() if alpha and bgr.ndim == 3 and bgr.shape[2] == 4 else None
    rgb = cv.cvtColor(bgr, cv.COLOR_GRAY2RGB if bgr.ndim == 2 else cv.COLOR_BGR2RGB)
    del bgr
    output_icc = SRGB
    if profile:
        icc = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        name = ImageCms.getProfileDescription(icc).strip().lower()
        # Do not run darktable's encoded sRGB through a second round-trip.
        if name in ("srgb", "srgb built-in", "srgb iec61966-2.1"):
            output_icc = profile
        else:
            rgb = convert16(rgb if rgb.dtype == np.uint16 else rgb.astype("u2") * 257, profile)
    if alpha:
        rgba = cv.cvtColor(rgb, cv.COLOR_RGB2RGBA)
        if mask is not None:
            rgba[:, :, 3] = mask if mask.dtype == rgb.dtype else mask.astype("u2") * 257
        rgb = rgba
    if depth == 8:
        rgb = to8(rgb)
    elif rgb.dtype == np.uint8:
        rgb = rgb.astype("u2") * 257
    return _orient(rgb, code), output_icc


def read(path, depth=None, alpha=False):
    return read_with_profile(path, depth, alpha)[0]
