"""Synthetic fixture. Pass a storage-checked temporary directory for TIFF tests.

Use the same Flatpak environment as the plugin. No private photographs, serial
numbers or geographic positions are used. Files stay inside a temporary folder.
"""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]

import numpy as np
from PIL import Image, TiffImagePlugin

import export_copy as ex


def tool(*args):
    return subprocess.check_output(["/app/bin/exiftool", "-config", "", *map(str, args)])


def inspect(path):
    return json.loads(tool("-j", "-n", "-a", "-G1", path))[0]


def create(folder):
    src = folder / "test %d-'\u6444\u5f71'.jpg"
    thumb = folder / "thumb.jpg"
    Image.new("RGB", (18, 12), "orange").save(thumb)
    exif = Image.Exif()
    exif[0x010F] = "Canon"
    exif[0x0110] = "Canon EOS 7D"
    # Synthetic Canon maker-note IFD with a single unsigned integer field.
    exif[0x8769] = {0x927C: struct.pack(">HHHIII", 1, 12, 4, 1, 1234567, 0)}
    Image.new("RGB", (200, 140), "red").save(src, exif=exif)
    tool(
        "-overwrite_original",
        "-IFD0:Orientation#=6",
        "-EXIF:ColorSpace#=65535",
        "-IFD0:Artist=Test Author",
        "-ExifIFD:LensModel=Example 42mm",
        "-ExifIFD:DateTimeOriginal=2020:02:11 13:15:33",
        "-ExifIFD:ISO=320",
        "-ExifIFD:FocalLength=42",
        "-ExifIFD:ExposureTime=1/125",
        "-ExifIFD:FNumber=4",
        "-ExifIFD:ExifImageWidth=200",
        "-ExifIFD:ExifImageHeight=140",
        "-GPSLatitude=0.25",
        "-GPSLatitudeRef=S",
        "-GPSLongitude=0.5",
        "-GPSLongitudeRef=W",
        "-GPSAltitude=5",
        "-GPSAltitudeRef#=1",
        "-IPTC:Keywords=Ocean",
        "-IPTC:Caption-Abstract=Sample",
        f"-ThumbnailImage<={thumb}",
        src,
    )
    xmp = folder / "fixture.xmp"
    xmp.write_text(
        """<x:xmpmeta xmlns:x="adobe:ns:meta/">
    <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
    <rdf:Description rdf:about="" xmlns:darktable="http://darktable.sf.net/"
        xmlns:dc="http://purl.org/dc/elements/1.1/"
        xmlns:tiff="http://ns.adobe.com/tiff/1.0/"
        xmlns:xmp="http://ns.adobe.com/xap/1.0/"
        xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
        darktable:history_end="17" crs:Exposure2012="+4.00"
        xmp:Rating="4" tiff:Orientation="6">
      <dc:title><rdf:Alt><rdf:li xml:lang="x-default">Ocean</rdf:li></rdf:Alt></dc:title>
    </rdf:Description></rdf:RDF></x:xmpmeta>""",
        encoding="utf-8",
    )
    tool("-overwrite_original", f"-XMP<={xmp}", src)
    assert b"darktable:history_end" in tool("-b", "-XMP", src)
    assert tool("-b", "-ThumbnailImage", src)
    return src


def check_formats(src, rgb):
    original = src.read_bytes()
    base = inspect(src)
    tags = [
        "IFD0:Make",
        "IFD0:Model",
        "IFD0:Artist",
        "ExifIFD:LensModel",
        "ExifIFD:DateTimeOriginal",
        "ExifIFD:ISO",
        "ExifIFD:ExposureTime",
        "ExifIFD:FNumber",
        "ExifIFD:FocalLength",
        "Canon:SerialNumber",
        "Composite:GPSLatitude",
        "Composite:GPSLongitude",
        "Composite:GPSAltitude",
        "IPTC:Keywords",
        "IPTC:Caption-Abstract",
        "XMP-dc:Title",
        "XMP-xmp:Rating",
    ]
    for fmt, codec in (("JPEG", "JPEG"), ("PNG", "PNG"), ("TIFF", "TIFF")):
        with warnings.catch_warnings(record=True) as messages:
            warnings.simplefilter("always", ex.MetadataWarning)
            out = ex.save_copy(rgb, src, fmt, quality=98, gps=dict(latitude=11, longitude=11))
        with Image.open(out) as rendered:
            assert rendered.format == codec and rendered.size == (103, 69)
            assert rendered.info["icc_profile"] == ex.SRGB
            delta = np.abs(np.asarray(rendered, dtype=float) - rgb)
            if codec == "JPEG":
                assert np.mean(delta) < 2
            else:
                assert not delta.any()
        assert src.read_bytes() == original
        actual = inspect(out)
        for tag in tags:
            assert tag in base and actual.get(tag) == base[tag], (
                fmt,
                tag,
                base.get(tag),
                actual.get(tag),
            )
        assert actual["IFD0:Orientation"] == 1
        assert actual["ExifIFD:ColorSpace"] == 1
        assert actual["ExifIFD:ExifImageWidth"] == 103 and actual["ExifIFD:ExifImageHeight"] == 69
        assert "XMP-tiff:Orientation" not in actual
        assert not any(key.endswith((":ThumbnailImage", ":PreviewImage")) for key in actual)
        xmp = tool("-b", "-XMP", out)
        assert b"darktable:" not in xmp and b"crs:Exposure" not in xmp
        print(
            f"{fmt}: {len(tags)} matching tags, sRGB, new dimensions, reset orientation, "
            f"no stale previews or edits. Warnings: {len(messages)}."
        )


def check_options(folder, src, rgb):
    bare = folder / "blank.png"
    Image.fromarray(rgb).save(bare)
    gps = dict(latitude=-1.125, longitude=2.375, elevation=-12.5)
    geo = inspect(ex.save_copy(rgb, bare, gps=gps))
    assert geo["Composite:GPSLatitude"] == gps["latitude"]
    assert geo["Composite:GPSLongitude"] == gps["longitude"]
    assert geo["Composite:GPSAltitude"] == gps["elevation"]
    clean = ex.save_copy(rgb, src, metadata=False, gps=gps)
    tags = inspect(clean)
    assert not any(key.startswith(("IFD0:", "GPS:", "XMP-", "ExifIFD:", "IPTC:")) for key in tags)
    missing = ex.save_copy(rgb, folder / "missing.raw")
    assert missing.is_file()
    low = ex.save_copy(rgb, bare, "jpg", quality=20, metadata=False)
    high = ex.save_copy(rgb, bare, "jpg", quality=99, metadata=False)
    with Image.open(low) as a, Image.open(high) as b:
        assert sum(a.quantization[0]) > sum(b.quantization[0])
    before = set(folder.iterdir())
    with patch.object(ex, "_exif", side_effect=OSError("test failure")):
        try:
            ex.save_copy(rgb, src)
        except OSError:
            pass
        else:
            raise AssertionError("Metadata failure was ignored")
    assert set(folder.iterdir()) == before
    print(
        "GPS supplementation, privacy mode, missing source, JPEG quality and failure cleanup passed."
    )


def check_dng_container(folder, rgb):
    # This is a deliberately synthetic TIFF-based DNG container, not a sensor
    # decoding test. Raw layout fields must not travel into the rendered JPEG.
    src = folder / "fixture.dng"
    ifd = TiffImagePlugin.ImageFileDirectory_v2()
    ifd.tagtype[50706] = 1
    ifd[50706] = bytes([1, 4, 0, 0])
    ifd[50708] = "Example camera"
    ifd[271] = "Fictional"
    ifd[272] = "Example model"
    raw = np.arange(12800, dtype=np.uint16).reshape(80, 160)
    Image.fromarray(raw).save(src, format="TIFF", tiffinfo=ifd)
    tool(
        "-overwrite_original",
        "-EXIF:LensModel=Example lens",
        "-EXIF:ISO=320",
        "-GPSLatitude=0.25",
        "-GPSLatitudeRef=N",
        "-GPSLongitude=0.5",
        "-GPSLongitudeRef=E",
        src,
    )
    before = inspect(src)
    original = src.read_bytes()
    after = inspect(ex.save_copy(rgb, src, "jpg"))
    assert before["File:FileType"] == "DNG" and before["IFD0:BitsPerSample"] == 16
    assert after["File:FileType"] == "JPEG" and after["File:BitsPerSample"] == 8
    for name in (
        "IFD0:Make",
        "IFD0:Model",
        "ExifIFD:LensModel",
        "ExifIFD:ISO",
        "Composite:GPSLatitude",
        "Composite:GPSLongitude",
    ):
        assert after[name] == before[name]
    assert not any(tag.endswith((":DNGVersion", ":UniqueCameraModel")) for tag in after)
    assert src.read_bytes() == original
    print("Synthetic 16-bit DNG container: camera, lens, ISO and GPS retained without raw layout.")


def check_preview_cleanup(folder, src, rgb):
    inspect_staged = ex._inspect
    injected = False

    def simulate_stale_preview(path):
        nonlocal injected
        if path != src and not injected:
            # Inject a real IFD1 thumbnail to exercise the cleanup branch, even
            # though ordinary ExifTool copying already filtered the source one.
            tool("-overwrite_original", "-ThumbnailImage<=" + str(folder / "thumb.jpg"), path)
            injected = True
        return inspect_staged(path)

    with patch.object(ex, "_inspect", side_effect=simulate_stale_preview):
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", ex.MetadataWarning)
            out = ex.save_copy(rgb, src, "jpg")
    assert injected and any(issubclass(n.category, ex.MetadataWarning) for n in recorded)
    assert not tool("-b", "-ThumbnailImage", out)
    assert inspect(out)["ExifIFD:LensModel"] == "Example 42mm"
    print("Injected stale preview: warning issued, old image removed and lens retained.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work_dir", type=Path, help="Existing storage-checked test directory")
    folder = parser.parse_args().work_dir.resolve(strict=True)
    y, x = np.indices((69, 103))
    rgb = np.stack((x * 2, y * 3, x + y), axis=2).astype(np.uint8)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        src = create(Path(temp))
        check_formats(src, rgb)
        check_options(Path(temp), src, rgb)
        check_dng_container(Path(temp), rgb)
        check_preview_cleanup(Path(temp), src, rgb)


if __name__ == "__main__":
    main()
