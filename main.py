"""Entry point executed by darktable inside the same Flatpak."""

import os, sys, json, traceback, warnings
from pathlib import Path

# darktable can replace LANG=zh_CN.UTF-8 with zh_CN (GB2312) at runtime.
# A running copy of the old Lua panel still starts us without -X utf8.
# Re-exec before resolving __file__ or loading any extension modules. Recover
# the original filesystem bytes instead of interpreting them a second time.
if __name__ == "__main__" and sys.getfilesystemencoding() != "utf-8":
    os.execve(
        sys.executable,
        [sys.executable, "-I", "-B", "-X", "utf8", *map(os.fsencode, sys.argv)],
        os.environb,
    )

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "lib")]


def catalog_gps(job):
    # Per-image values only, never store these in the shared batch recipe.
    path = job / "catalog"
    if not path.is_file():
        return None
    fields = path.read_text(encoding="ascii").splitlines()
    if len(fields) < 2:
        return None
    return dict(zip(("latitude", "longitude", "elevation"), map(float, fields)))


def main(job, source, mode, count):
    from vision import Detector, scaled
    from engine import render, save_copy, write_json, NATURAL
    from rgbio import read_with_profile
    from export_copy import MetadataWarning
    import numpy as np

    rgb, icc = read_with_profile(job / "input.png")
    if rgb.dtype != np.uint16 and ((job / "catalog").exists() or source.suffix.lower() == ".arw"):
        raise ValueError("收到旧版 8 位输入，请重启 darktable 以加载 16 位面板")
    d = Detector()
    try:
        a = d.analyze(rgb)
    finally:
        d.close()
    if mode == "edit":
        from studio import edit

        prefs = (
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "darktable"
            / "guangyan.json"
        )
        p = edit(scaled(rgb, 1550), a, count, prefs)
        if p is None:
            return
    elif mode == "quick":
        p = dict(NATURAL)
    elif mode == "reuse":
        p = json.loads((job / "params.json").read_text(encoding="utf-8"))
    else:
        raise ValueError(mode)
    if mode != "reuse":
        # Coordinates of local brush corrections apply only to the reference frame.
        write_json(job / "params.json", {k: v for k, v in p.items() if k != "strokes"})
    settings = p.pop("_export", {})
    result = render(rgb, a, p)
    if not settings and np.array_equal(result, rgb):
        (job / "skip").write_text("unchanged", encoding="utf-8")
        return
    with warnings.catch_warnings(record=True) as notices:
        warnings.simplefilter("always", MetadataWarning)
        dest = save_copy(
            result,
            source,
            fmt=settings.get("fmt", "png"),
            quality=settings.get("quality", 95),
            depth=settings.get("depth"),
            icc_profile=icc,
            metadata=settings.get("metadata", True),
            gps=catalog_gps(job) if settings.get("metadata", True) else None,
        )
    issues = [str(n.message) for n in notices if issubclass(n.category, MetadataWarning)]
    if issues:
        print(*issues, file=sys.stderr, sep="\n")
        if (job / "catalog").exists():
            (job / "notice").write_text(issues[0], encoding="utf-8")
    # Lua reads the path in binary mode. Keep the exact filesystem bytes.
    (job / "result").write_bytes(os.fsencode(dest))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    try:
        from gy_locale import configure_locale

        configure_locale()
        main(folder, Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    except Exception as e:
        traceback.print_exc()
        (folder / "error").write_text(
            type(e).__name__ + " " + str(e)[:165], encoding="utf-8", errors="backslashreplace"
        )
        sys.exit(1)
