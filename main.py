"""Entry point executed inside Flatpak or a dedicated native Python environment."""

import os, sys, json, warnings
from pathlib import Path

# darktable can replace LANG=zh_CN.UTF-8 with zh_CN (GB2312) at runtime.
# A running copy of the old Lua panel still starts us without -X utf8.
# Re-exec before resolving __file__ or loading any extension modules. Recover
# the original filesystem bytes instead of interpreting them a second time.
if __name__ == "__main__" and os.name != "nt" and sys.getfilesystemencoding() != "utf-8":
    os.execve(
        sys.executable,
        [sys.executable, "-I", "-B", "-X", "utf8", *map(os.fsencode, sys.argv)],
        os.environb,
    )

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from gy_paths import BASE

NATIVE = sys.platform in ("win32", "darwin")
if not NATIVE:
    sys.path.insert(1, str(BASE / "lib"))
import gy_log


def catalog_gps(job):
    # Per-image values only, never store these in the shared batch recipe.
    path = job / "catalog"
    if not path.is_file():
        return None
    fields = path.read_text(encoding="ascii").splitlines()
    if len(fields) < 2:
        return None
    return dict(zip(("latitude", "longitude", "elevation"), map(float, fields)))


def locate_photo(job, source):
    """Offer a real input when only the catalog thumbnail is available."""
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    dialog = Gtk.MessageDialog(
        title="光颜 · 原片不可用",
        message_type=Gtk.MessageType.WARNING,
        text="无法读取原片",
    )
    dialog.add_button("取消", Gtk.ResponseType.CANCEL)
    dialog.add_button("选择本机照片…", Gtk.ResponseType.YES)
    dialog.add_button("重试原片", Gtk.ResponseType.APPLY)
    dialog.set_default_response(Gtk.ResponseType.APPLY)
    dialog.format_secondary_text(
        f"{source.name}\n\n光台的缩略图不能用于全尺寸精修。请接回存储卡或移动硬盘后重试。"
        "\n\n也可以选择本机照片。光颜会通过 darktable 导入并打开所选照片，"
        "保留旧图库记录，不会自动套用旧照片的编辑历史。"
    )
    try:
        while True:
            response = dialog.run()
            if response == Gtk.ResponseType.APPLY:
                photo = source
            elif response == Gtk.ResponseType.YES:
                picker = Gtk.FileChooserDialog(
                    title="光颜 · 选择本机照片",
                    transient_for=dialog,
                    action=Gtk.FileChooserAction.OPEN,
                )
                picker.add_button("取消", Gtk.ResponseType.CANCEL)
                picker.add_button("导入并打开", Gtk.ResponseType.ACCEPT)
                picker.set_default_response(Gtk.ResponseType.ACCEPT)
                try:
                    if picker.run() != Gtk.ResponseType.ACCEPT or not picker.get_filename():
                        continue
                    photo = Path(picker.get_filename())
                finally:
                    picker.destroy()
            else:
                return
            try:
                with photo.open("rb") as stream:
                    if not stream.read(1):
                        raise OSError("empty file")
            except OSError:
                dialog.set_property("text", "仍无法读取照片，请检查连接和文件权限")
                continue
            (job / "chosen").write_bytes(os.fsencode(photo))
            return
    finally:
        dialog.destroy()


def main(job, source, mode, count):
    if mode == "locate":
        return locate_photo(job, source)

    from vision import Detector, scaled
    from engine import render, save_copy, write_json, NATURAL
    from rgbio import read_with_profile
    import calibration
    from export_copy import MetadataWarning
    import numpy as np

    with gy_log.stage("input"):
        rgb, icc = read_with_profile(job / "input.png")
    if rgb.dtype != np.uint16 and ((job / "catalog").exists() or source.suffix.lower() == ".arw"):
        raise ValueError("收到旧版 8 位输入，请重启 darktable 以加载 16 位面板")
    with gy_log.stage("models"):
        d = Detector()
    try:
        with gy_log.stage("detection"):
            a = d.analyze(rgb)
        gy_log.event("analysis", faces=len(a.faces), poses=len(a.poses), depth=rgb.itemsize * 8)
    finally:
        d.close()
    camera = calibration.identify(source) if mode != "quick" else ""
    if mode == "edit":
        from studio import edit

        prefs = gy_log.BASE / "guangyan.json"
        with gy_log.stage("editor"):
            p = edit(scaled(rgb, 1550), a, count, prefs, camera, rgb)
        if p is None:
            gy_log.event("editor", "cancel")
            return
    elif mode == "quick":
        p = dict(NATURAL)
    elif mode == "reuse":
        p = json.loads((job / "params.json").read_text(encoding="utf-8"))
        p.pop("jaw_points", None)
        p.pop("strokes", None)
    else:
        raise ValueError(mode)
    if mode != "reuse":
        # Spatial corrections belong only to the reference frame.
        write_json(
            job / "params.json",
            {k: v for k, v in p.items() if k not in ("strokes", "jaw_points", "_jaws")},
        )
    settings = p.pop("_export", {})
    # Profile contents must never be copied from the first file of a batch.
    p.pop("_input_fit", None)
    if p.get("input_mode", "off") != "off":
        fit, _ = calibration.resolve(camera, gy_log.BASE)
        p["_input_fit"] = fit
        active = calibration.allowed(fit, p["input_mode"])
        gy_log.event("input_calibration", "applied" if active else "skipped", mode=p["input_mode"])
    with gy_log.stage(
        "render",
        lut="external" if p.get("cube_path") else "builtin" if p.get("profile") else "none",
    ):
        result = render(rgb, a, p)
    if not settings and np.array_equal(result, rgb):
        gy_log.event("render", "unchanged")
        (job / "skip").write_text("unchanged", encoding="utf-8")
        return
    with (
        gy_log.stage(
            "save",
            format=settings.get("fmt", "png"),
            depth=settings.get("depth", rgb.itemsize * 8),
            metadata=bool(settings.get("metadata", True)),
        ),
        warnings.catch_warnings(record=True) as notices,
    ):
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
        gy_log.event("metadata", "warning", count=len(issues))
        if (job / "catalog").exists():
            (job / "notice").write_text(issues[0], encoding="utf-8")
    # Lua reads the path in binary mode. Keep the exact filesystem bytes.
    (job / "result").write_bytes(os.fsencode(dest))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    try:
        context = folder / "config"
        if context.is_file():
            gy_log.setup(
                Path(os.fsdecode(context.read_bytes())), folder.name.removeprefix("guangyan-")
            )
        else:
            gy_log.setup(gy_log.BASE)
        gy_log.event(
            "worker", "begin", mode=sys.argv[3], count=int(sys.argv[4]), **gy_log.environment()
        )
        if NATIVE:
            from native.runtime import prepare_environment

            prepare_environment()
        from gy_locale import configure_locale

        configure_locale()
        source = (
            os.fsdecode((folder / "source").read_bytes())
            if sys.argv[2] == "@source" and (folder / "source").is_file()
            else sys.argv[2]
        )
        main(folder, Path(source), sys.argv[3], int(sys.argv[4]))
        gy_log.event("worker")
    except Exception as e:
        gy_log.event("worker", "failed", exc=e)
        (folder / "error").write_text(
            type(e).__name__ + " " + str(e)[:165], encoding="utf-8", errors="backslashreplace"
        )
        sys.exit(1)
