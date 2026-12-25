"""Local checks. No GUI, photo library, downloads or installer configuration edits."""

from pathlib import Path
import sys

from .runtime import prepare_environment


def check_runtime():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("原生环境需要 Python 3.12。请使用对应系统的安装入口。")
    prepare_environment()
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        gi.require_foreign("cairo")
        from gi.repository import Gtk
        import cv2
        import mediapipe as mp
        import numpy as np
        import PIL.ImageCms
        import rgbio
        import studio  # noqa: F401
        from export_copy import _exif

        for module in (gi, cv2, mp, np, PIL):
            if not Path(module.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
                raise RuntimeError(f"原生环境加载了环境外依赖 {module.__name__}。")
        if Gtk.get_major_version() != 3 or Gtk.get_minor_version() < 24:
            raise RuntimeError("需要 Gtk 3.24。")
        probe = np.arange(65535, dtype=np.uint16).reshape(85, 257, 3)
        if not np.array_equal(rgbio.convert16(probe, rgbio.SRGB), probe):
            raise RuntimeError("16 位 ICC 颜色转换验证失败。")
        ok, data = cv2.imencode(".png", probe)
        if not ok or not np.array_equal(cv2.imdecode(data, cv2.IMREAD_UNCHANGED), probe):
            raise RuntimeError("OpenCV 16 位 PNG 编解码验证失败。")
        version = _exif(
            ["-ver"], config="guangyan.config", cwd=Path(__file__).resolve().parents[1]
        ).strip()
        if not version.split(".")[0].isdigit() or int(version.split(".")[0]) < 13:
            raise RuntimeError("ExifTool 版本读取失败。")
    except Exception as exc:
        raise RuntimeError(f"原生依赖验证失败。{exc}") from exc
    print(
        f"Python {sys.version.split()[0]} / Gtk 3.{Gtk.get_minor_version()} / "
        f"MediaPipe {mp.__version__} / OpenCV {cv2.__version__} / "
        f"NumPy {np.__version__} / ExifTool {version}"
    )


def check_models():
    try:
        import numpy as np
        from vision import Detector

        detector = Detector()
        try:
            detector.analyze(np.zeros((128, 128, 3), dtype=np.uint16))
        finally:
            detector.close()
    except Exception as exc:
        raise RuntimeError(f"MediaPipe 本地模型初始化或推理失败。{exc}") from exc
    print("本地人脸、姿态与人物分割模型自检通过。")
