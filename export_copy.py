"""Publish an RGB render without overwriting an image or its sidecar.

ExifTool reads the original (including supported raw files), never writes it,
and only sees a staging image as the metadata write target. Deliberately
exclude raster layout, previews and editor instructions. MakerNotes are copied
as a block when writable. A metadata error cannot publish a misleading copy.
"""

import ctypes
import errno
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import warnings

from PIL import Image, ImageCms

SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
_FORMATS = {
    "png": ("PNG", ".png"),
    "jpg": ("JPEG", ".jpg"),
    "jpeg": ("JPEG", ".jpg"),
    "tif": ("TIFF", ".tif"),
    "tiff": ("TIFF", ".tif"),
}
# Do not use -all:all: that can bring raw calibration fields or embedded edit
# history into a newly rendered image. Preserve standard descriptive namespaces.
_COPY = (
    "-IFD0:Make",
    "-IFD0:Model",
    "-IFD0:ImageDescription",
    "-IFD0:Artist",
    "-IFD0:Copyright",
    "-IFD0:XP*",
    "-IFD0:Rating",
    "-IFD0:RatingPercent",
    "-IFD0:XResolution",
    "-IFD0:YResolution",
    "-IFD0:ResolutionUnit",
    "-IFD0:ModifyDate",
    "-IFD0:Software",
    "-ExifIFD:all",
    "-GPS:all",
    "-MakerNotes",
    "-IPTC:all",
    "-XMP-dc:all",
    "-XMP-xmp:all",
    "-XMP-xmpRights:all",
    "-XMP-iptcCore:all",
    "-XMP-iptcExt:all",
    "-XMP-photoshop:all",
    "-XMP-exif:all",
    "-XMP-exifEX:all",
    "-XMP-aux:all",
    "-XMP-plus:all",
    "-XMP-lr:HierarchicalSubject",
    "-XMP-cc:all",
    "-XMP-drone-dji:all",
    "-XMP-tiff:Make",
    "-XMP-tiff:Model",
    "-XMP-tiff:Artist",
    "-XMP-tiff:Copyright",
    "-XMP-tiff:ImageDescription",
    "--IFD1:all",
    "--SubIFD:all",
    "--InteropIFD:all",
    "--PreviewIFD:all",
    "--Orientation",
    "--PreviewImage*",
    "--Thumbnail*",
    "--JpgFromRaw*",
    "--ImageWidth",
    "--ImageHeight",
    "--ExifImageWidth",
    "--ExifImageHeight",
    "--ColorSpace",
    "--ICCProfile",
    "--PixelXDimension",
    "--PixelYDimension",
    "--XMP-dc:Format",
    "--XMP-photoshop:ColorMode",
    "--XMP-photoshop:ICCProfile",
    "--XMP-photoshop:DocumentAncestors",
    "--XMP-photoshop:History",
)
_AUDIT = (
    "IFD0:Make",
    "IFD0:Model",
    "IFD0:Artist",
    "IFD0:Copyright",
    "ExifIFD:DateTimeOriginal",
    "ExifIFD:LensModel",
    "ExifIFD:ISO",
    "ExifIFD:ExposureTime",
    "ExifIFD:FNumber",
    "ExifIFD:FocalLength",
    "GPS:GPSLatitude",
    "GPS:GPSLongitude",
    "GPS:GPSAltitude",
    "GPS:GPSLatitudeRef",
    "GPS:GPSLongitudeRef",
    "GPS:GPSAltitudeRef",
    "XMP-exif:GPSLatitude",
    "XMP-exif:GPSLongitude",
    "XMP-dc:Title",
    "XMP-dc:Subject",
    "XMP-dc:Description",
    "XMP-xmp:Rating",
    "IPTC:Keywords",
    "IPTC:Caption-Abstract",
)


class MetadataWarning(UserWarning):
    """The copy was made, but a metadata container or tag has a limitation."""


def _exif(args, pass_fds=()):
    binary = "/app/bin/exiftool"
    if not os.path.isfile(binary):
        binary = shutil.which("exiftool")
    if not binary:
        raise OSError("未找到 ExifTool，无法保留原片元数据")
    try:
        result = subprocess.run(
            [binary, "-config", "", *args],
            capture_output=True,
            timeout=90,
            encoding="utf-8",
            errors="replace",
            pass_fds=pass_fds,
            check=False,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
        )
    except subprocess.TimeoutExpired as exc:
        raise OSError("ExifTool 处理元数据超时") from exc
    for line in result.stderr.splitlines():
        # A source without transferable metadata is normal, e.g. a screenshot.
        if not line.strip() or "No writable tags set from" in line:
            continue
        message = line.split(" - /", 1)[0].strip()[:240]
        if result.returncode or line.startswith("Error") or "Error opening file" in line:
            raise OSError("元数据处理失败 · " + message)
        if "Creating non-standard IPTC in PNG" in message:
            message = "PNG 中的 IPTC 已保留，但部分软件无法识别"
        warnings.warn(message, MetadataWarning, stacklevel=3)
    if result.returncode:
        raise OSError(f"ExifTool 元数据处理失败（{result.returncode}）")
    return result.stdout


def _inspect(path):
    data = _exif(
        [
            "-j",
            "-n",
            "-a",
            "-G1",
            *("-" + name for name in _AUDIT),
            "-MakerNotes",
            "-ExifIFD:ColorSpace",
            "-IFD0:Orientation",
            "-ExifImageWidth",
            "-ExifImageHeight",
            "-ThumbnailImage",
            "-PreviewImage",
            os.fspath(path.absolute()),
        ]
    )
    try:
        return json.loads(data)[0]
    except (ValueError, IndexError, TypeError) as exc:
        raise OSError("ExifTool 未能读回元数据") from exc


def _gps_args(meta, gps):
    """Supplement missing coordinates; never override the original camera fix."""
    if not gps or any(
        f"{group}:GPSLatitude" in meta and f"{group}:GPSLongitude" in meta
        for group in ("GPS", "XMP-exif")
    ):
        return []
    try:
        lat = float(gps["latitude"])
        lon = float(gps["longitude"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        warnings.warn("目录中的 GPS 坐标不完整或无效，未补写", MetadataWarning, stacklevel=3)
        return []
    args = [
        f"-GPS:GPSLatitude#={abs(lat):.10f}",
        "-GPS:GPSLatitudeRef=" + ("S" if lat < 0 else "N"),
        f"-GPS:GPSLongitude#={abs(lon):.10f}",
        "-GPS:GPSLongitudeRef=" + ("W" if lon < 0 else "E"),
    ]
    if gps.get("elevation") is not None and "GPS:GPSAltitude" not in meta:
        try:
            alt = float(gps["elevation"])
            if math.isfinite(alt):
                args += [
                    f"-GPS:GPSAltitude#={abs(alt):.3f}",
                    f"-GPS:GPSAltitudeRef#={int(alt < 0)}",
                ]
        except (TypeError, ValueError):
            warnings.warn("目录中的海拔无效，未补写", MetadataWarning, stacklevel=3)
    return args


def _metadata(src, dst, width, height, gps):
    existing = src.is_file()
    before = _inspect(src) if existing else {}
    extra = _gps_args(before, gps)
    if not existing and not extra:
        return
    assignments = [
        "-IFD0:Orientation#=1",
        "-ExifIFD:ColorSpace#=1",
        f"-ExifIFD:ExifImageWidth={width}",
        f"-ExifIFD:ExifImageHeight={height}",
        *extra,
        os.fspath(dst.absolute()),
    ]
    options = ["-overwrite_original"]
    if existing:
        path = os.fspath(src.absolute())
        # -TagsFromFile treats percent escapes as filename templates. Use
        # a read-only inherited FD for literal paths containing a percent.
        if "%" in path:
            with src.open("rb") as handle:
                fd = handle.fileno()
                _exif(
                    [*options, "-TagsFromFile", f"/proc/self/fd/{fd}", *_COPY, *assignments],
                    pass_fds=(fd,),
                )
        else:
            _exif([*options, "-TagsFromFile", path, *_COPY, *assignments])
    else:
        _exif([*options, *assignments])
    after = _inspect(dst)
    if any(key.endswith((":ThumbnailImage", ":PreviewImage")) for key in after):
        # ExifTool treats camera-specific maker notes as a single opaque block.
        # Discard that block if a vendor embeds the old preview inside it.
        warnings.warn(
            "厂商数据中含旧预览，已尝试移除相关预览与 MakerNotes", MetadataWarning, stacklevel=3
        )
        _exif(
            [
                "-overwrite_original",
                "-IFD1:all=",
                "-MakerNotes=",
                "-ThumbnailImage=",
                "-PreviewImage=",
                os.fspath(dst.absolute()),
            ]
        )
        after = _inspect(dst)
    expected = {
        "IFD0:Orientation": 1,
        "ExifIFD:ColorSpace": 1,
        "ExifIFD:ExifImageWidth": width,
        "ExifIFD:ExifImageHeight": height,
    }
    if any(after.get(key) != value for key, value in expected.items()):
        raise OSError("导出的方向、色彩空间或尺寸标签校验失败")
    if extra and not all("GPS:" + key in after for key in ("GPSLatitude", "GPSLongitude")):
        raise OSError("目录 GPS 写入后未能读回")
    missing = [key for key in _AUDIT if key in before and key not in after]
    if missing:
        raise OSError("元数据未完整写入 · " + ", ".join(missing[:5]))
    if any(k.startswith("ExifIFD:MakerNote") for k in before) and not any(
        k.startswith("ExifIFD:MakerNote") for k in after
    ):
        warnings.warn("原片的厂商私有 MakerNotes 未能写入", MetadataWarning, stacklevel=3)
    if any(key.endswith((":ThumbnailImage", ":PreviewImage")) for key in after):
        raise OSError("副本仍含旧预览，已取消保存")


def _publish(staged, destination):
    try:
        os.link(staged, destination)
        return
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.ENOSYS, errno.EOPNOTSUPP, errno.EXDEV):
            raise
    # Prefer an atomic Linux rename with RENAME_NOREPLACE when hard links
    # are unavailable. The staging directory resides on the destination disk.
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is not None:
        if rename(-100, os.fsencode(staged), -100, os.fsencode(destination), 1) == 0:
            return
        code = ctypes.get_errno()
        if code not in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP, errno.EXDEV, errno.EPERM):
            raise OSError(code, os.strerror(code), destination)
    # Filesystems lacking both operations retain exclusive creation semantics.
    with staged.open("rb") as src:
        dest = destination.open("xb")
        try:
            with dest:
                shutil.copyfileobj(src, dest, length=1024 * 1024)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise


def save_copy(image, source, fmt="png", quality=95, metadata=True, gps=None):
    """Save 8-bit sRGB as JPEG, lossless PNG or lossless TIFF. Return a new Path."""
    source = Path(source)
    key = str(fmt).lower().lstrip(".")
    if key not in _FORMATS:
        raise ValueError("导出格式需为 JPG、PNG 或 TIFF")
    kind, suffix = _FORMATS[key]
    options = {}
    if kind == "JPEG":
        options.update(quality=max(1, min(100, int(quality))), subsampling=0)
    elif kind == "PNG":
        options.update(compress_level=3)
    else:
        options.update(compression="tiff_adobe_deflate")
    stem = source.stem
    while len(os.fsencode(stem)) > 200:
        stem = stem[:-1]
    with tempfile.TemporaryDirectory(dir=source.parent, prefix=".guangyan-") as folder:
        staged = Path(folder) / ("render" + suffix)
        with staged.open("xb") as handle:
            Image.fromarray(image).save(handle, format=kind, icc_profile=SRGB, **options)
        if metadata:
            _metadata(source, staged, image.shape[1], image.shape[0], gps)
        for i in range(1, 10000):
            candidate = source.with_name(stem + "-光颜" + ("" if i == 1 else f"-{i}") + suffix)
            try:
                _publish(staged, candidate)
            except FileExistsError:
                continue
            return candidate
    raise FileExistsError("请清理重名副本")
