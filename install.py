#!/usr/bin/env python3
"""Install or detach 光颜 for the current user's darktable.

This is an in-place installation, so keep this directory mounted. The
installer edits only its own block in luarc and never opens a photo database.
"""

import argparse
import base64
import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


if __name__ == "__main__" and os.name != "nt" and sys.getfilesystemencoding() != "utf-8":
    os.execv(
        sys.executable, [sys.executable, "-I", "-B", "-X", "utf8", *map(os.fsencode, sys.argv)]
    )

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gy_log

APP = "org.darktable.Darktable"
ROOT = Path(__file__).resolve().parent
LIB = ROOT / "lib"
MODELS = ROOT / "models"
DEFAULT_CONFIG = Path.home() / ".var" / "app" / APP / "config" / "darktable"
START = b"-- >>> guangyan managed by install.py >>>"
END = b"-- <<< guangyan managed by install.py <<<"
BOM = b"\xef\xbb\xbf"


def run_check(code, *args):
    subprocess.run(
        [
            "flatpak",
            "run",
            "--command=python3",
            "--unshare=network",
            "--env=OPENBLAS_NUM_THREADS=1",
            APP,
            "-B",
            "-I",
            "-X",
            "utf8",
            "-c",
            """import sys
sys.path.insert(0, sys.argv.pop(1))
from gy_locale import configure_locale
selected_locale = configure_locale()
"""
            + code,
            str(ROOT),
            *map(str, args),
        ],
        check=True,
        timeout=100,
    )


def check_runtime():
    run_check("""
import platform, sys, shutil
if sys.version_info[:2] != (3, 14) or platform.machine() != 'x86_64':
    sys.exit('当前依赖锁定为 Flatpak 的 Python 3.14 / x86_64，未改动配置。')
import gi, cairo
if not shutil.which("exiftool"):
    sys.exit("Flatpak 内未找到 ExifTool，无法保留原片元数据。")
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GdkPixbuf
""")


def check_imports():
    run_check(
        """
import os, sys, tempfile
from pathlib import Path
root = Path(sys.argv[1])
if not all((root/name).is_file() for name in ("guangyan.lua", "guangyan.config")):
    sys.exit('Flatpak 无法读取插件，请检查安装位置和文件访问权限。')
sys.path[:0] = [str(root), str(root/'lib')]
with tempfile.TemporaryDirectory() as work:
    os.environ['MPLCONFIGDIR'] = work
    import cv2, numpy, mediapipe, PIL.Image, PIL.ImageCms
    import vision, skin, geometry, filters, engine, studio, layout, collage, profiles, lut3d, export_copy
    import rgbio
    probe = numpy.arange(65535, dtype=numpy.uint16).reshape(85,257,3)
    if not numpy.array_equal(rgbio.convert16(probe, rgbio.SRGB), probe):
        sys.exit("LittleCMS 16 位色彩转换校验失败。")
    for module in (cv2,numpy,mediapipe,PIL):
        if not Path(module.__file__).resolve().is_relative_to(root/'lib'):
            sys.exit('未从独立目录加载依赖 ' + module.__name__)
    print('Flatpak Python', sys.version.split()[0], 'MediaPipe', mediapipe.__version__,
          'OpenCV', cv2.__version__, 'NumPy', numpy.__version__)
    print('Flatpak locale', selected_locale)
""",
        ROOT,
    )


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.digest()


def wheel_ok(filename):
    """Check unpacked files using the local wheel RECORD, without any network."""
    project, version, _ = filename.split("-", 2)
    record = LIB / f"{project}-{version}.dist-info" / "RECORD"
    if not record.is_file():
        return False
    checked = 0
    try:
        with record.open("r", encoding="utf8", newline="") as f:
            for name, digest, size in csv.reader(f):
                path = LIB / name
                if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
                    return False
                if not path.is_file() or (size and path.stat().st_size != int(size)):
                    return False
                if digest:
                    actual = base64.urlsafe_b64encode(sha(path)).rstrip(b"=").decode()
                    if digest != "sha256=" + actual:
                        return False
                    checked += 1
        return checked > 0
    except (OSError, ValueError, csv.Error):
        return False


def wheel_url(name, digest):
    project, version, _ = name.split("-", 2)
    url = f"https://pypi.org/pypi/{project.replace('_', '-')}/{version}/json"
    with urllib.request.urlopen(url, timeout=45) as f:
        data = json.load(f)
    for wheel in data["urls"]:
        if (
            wheel["filename"] == name
            and wheel["digests"]["sha256"] == digest
            and wheel["url"].startswith("https://files.pythonhosted.org/")
        ):
            return wheel["url"]
    raise RuntimeError(f"找不到匹配的 PyPI 文件或哈希不同 {name}")


def download(url, dest, digest):
    with urllib.request.urlopen(url, timeout=100) as response, dest.open("xb") as f:
        shutil.copyfileobj(response, f, length=1024 * 1024)
    if sha(dest).hex() != digest:
        raise RuntimeError(f"下载文件 SHA-256 不匹配 {dest.name}")


def unpack(name, archive, tmp):
    stage = tmp / "unpacked"
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            member = PurePosixPath(info.filename)
            if (
                member.is_absolute()
                or ".." in member.parts
                or stat.S_ISLNK(info.external_attr >> 16)
            ):
                raise RuntimeError(f"压缩包路径无效 {name}")
        z.extractall(stage)
    for path in stage.rglob("*"):
        if path.is_file():
            dest = LIB / path.relative_to(stage)
            if not dest.resolve().is_relative_to(LIB) or dest.is_symlink():
                raise RuntimeError(f"依赖路径越界 {dest}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, dest)


def ensure_deps(offline, native=False):
    sources = json.loads((ROOT / "sources.json").read_text(encoding="utf8"))
    pending = []
    for key, digest in sources.items():
        if native and key.endswith(".whl"):
            continue
        name = key.rsplit("/", 1)[-1]
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise RuntimeError("无效 SHA-256")
        if key.startswith("https://storage.googleapis.com/mediapipe-models/") and re.fullmatch(
            r"[a-z0-9_]+\.(?:task|tflite)", name
        ):
            dest = MODELS / name
            if not dest.is_file() or sha(dest).hex() != digest:
                pending.append((key, digest, MODELS))
        elif re.fullmatch(r"[A-Za-z0-9._+-]+\.whl", key):
            if not wheel_ok(key):
                pending.append((key, digest, LIB))
        else:
            raise RuntimeError(f"无法识别的来源 {key}")
    if pending and offline:
        raise RuntimeError(
            "离线检查发现依赖缺失或损坏，请联网重新安装\n"
            + "\n".join(k.rsplit("/", 1)[-1] for k, _, _ in pending)
        )
    destinations = sorted({d for _, _, d in pending})
    guard = Path.home() / ".local/bin/codex-project-storage"
    if destinations and guard.exists():
        subprocess.run([guard, "check", *destinations], check=True)
    for directory in destinations:
        if directory.is_symlink():
            raise RuntimeError("拒绝向符号链接写入依赖")
        directory.mkdir(exist_ok=True)
    for key, digest, directory in pending:
        name = key.rsplit("/", 1)[-1]
        print("下载并校验", name, flush=True)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            path = Path(tmp) / name
            url = key if directory == MODELS else wheel_url(key, digest)
            download(url, path, digest)
            if directory == MODELS:
                os.replace(path, MODELS / name)
            else:
                unpack(name, path, Path(tmp))
                if not wheel_ok(name):
                    raise RuntimeError(f"依赖解包不完整 {name}")
    print(f"已检查 {sum(not native or not k.endswith('.whl') for k in sources)} 项依赖。")


def lua_string(path):
    # Fixed-width decimal escapes also handle newlines and quotes in filenames.
    return (
        '"'
        + "".join(f"\\{ord(c):03d}" if ord(c) < 32 or c in '"\\' else c for c in str(path))
        + '"'
    )


def default_config(system):
    if system == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "darktable"
    if system == "darwin":
        return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "darktable"
    return DEFAULT_CONFIG


def startup_block(python=None):
    plugin = lua_string(ROOT / "guangyan.lua")
    directory = lua_string(ROOT)
    if python:
        if sys.platform == "win32" and any(
            char in str(p) for p in (ROOT, python) for char in '%!"\n\r'
        ):
            raise RuntimeError(
                "请将安装目录和 Python 环境移至不含 %、! 或引号的路径。照片名不受此限制。"
            )
        directory += ", " + lua_string(python)
    return (
        START
        + f"""
do
  local ok, err = pcall(function()
    local dt = require 'darktable'
    if dt.configuration.has_gui and not _G.guangyan_loaded then
      _G.guangyan_loaded = dofile({plugin})({directory})
    end
  end)
  if not ok then
    io.stderr:write("[光颜] " .. tostring(err) .. "\\n")
    pcall(function() require 'darktable'.print_error("[光颜] " .. tostring(err)) end)
  end
end
""".encode("utf-8")
        + END
        + b"\n"
    )


def updated(original, remove, python=None):
    # Prepending keeps a user's trailing Lua "return" legal. Unrelated bytes,
    # including whitespace, UTF-8 markers and final newline, are preserved.
    prefix = BOM if original.startswith(BOM) else b""
    body = original[len(prefix) :]
    if START in body or END in body:
        pattern = re.compile(
            rb"(?ms)^" + re.escape(START) + rb"\r?\n.*?^" + re.escape(END) + rb"(?:\r?\n|\Z)"
        )
        if body.count(START) != 1 or body.count(END) != 1 or not pattern.search(body):
            raise RuntimeError("luarc 中插件标记不完整或重复，已保留原文件。")
        body = pattern.sub(b"", body, count=1)
    return prefix + (b"" if remove else startup_block(python)) + body


def configure(config, remove, verify, python=None):
    path = config / "luarc"
    if path.is_symlink():
        raise RuntimeError("luarc 是符号链接，请先确认目标配置。")
    existed = path.exists()
    before = path.read_bytes() if existed else b""
    after = updated(before, remove, python)
    if verify:
        if before != after:
            raise RuntimeError("依赖有效，但当前 luarc 未指向这个安装目录。")
        print("启动配置正确。")
        return
    if before == after:
        print("配置无需改动。")
        return
    config.mkdir(parents=True, exist_ok=True)
    if existed:
        with tempfile.NamedTemporaryFile(
            dir=config, prefix="luarc.guangyan-", suffix=".bak", delete=False
        ) as backup:
            backup.write(before)
        print("原配置备份", backup.name)
    with tempfile.NamedTemporaryFile(dir=config, prefix=".luarc.", delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(after)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        if existed:
            shutil.copymode(path, tmp)
        if existed != path.exists() or (existed and path.read_bytes() != before):
            raise RuntimeError("luarc 在安装期间发生变化，未覆盖。")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    print("已更新", path)


def main():
    parser = argparse.ArgumentParser(description="就地安装光颜。安装后请保留当前目录。")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="darktable 配置目录，默认使用系统相应的 darktable 用户配置",
    )
    parser.add_argument(
        "--native", action="store_true", help="在专用 Python 环境中安装 Windows 或 macOS 版"
    )
    parser.add_argument("--offline", action="store_true", help="禁止下载并检查本地依赖")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--uninstall", action="store_true", help="仅移除启动块，保留文件、照片及用户设置"
    )
    mode.add_argument("--verify", action="store_true", help="只读检查本地依赖和启动配置，不联网")
    mode.add_argument(
        "--diagnose", action="store_true", help="离线检查环境、启动项并输出可复制的诊断记录"
    )
    args = parser.parse_args()
    args.native = args.native or sys.platform in ("win32", "darwin")
    if args.native and sys.platform not in ("win32", "darwin"):
        parser.error("--native 仅适用于 Windows 和 macOS。")
    config = (args.config or default_config(sys.platform)).expanduser().absolute()
    gy_log.setup(config)
    if args.diagnose:
        print(gy_log.report(), flush=True)
        args.verify = True
    python = Path(sys.executable).absolute() if args.native else None
    if not args.uninstall:
        if not (ROOT / "guangyan.lua").is_file():
            raise RuntimeError("插件不完整，缺少 guangyan.lua。")
        if args.native:
            from native.runtime import prepare_environment

            prepare_environment()
            from native.check import check_runtime as native_check, check_models

            native_check()
            ensure_deps(args.offline or args.verify, native=True)
            check_models()
        else:
            check_runtime()
            ensure_deps(args.offline or args.verify)
            check_imports()
    configure(config, args.uninstall, args.verify, python)
    if not args.verify and not args.uninstall:
        gy_log.event("install", **gy_log.environment())
    if not args.verify:
        print(
            ("已卸载光颜启动项。" if args.uninstall else "已安装光颜。")
            + "下次启动 darktable 后生效。"
        )


if __name__ == "__main__":
    try:
        main()
    except (
        RuntimeError,
        ValueError,
        OSError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
        ImportError,
    ) as exc:
        if (
            not any(flag in sys.argv for flag in ("--verify", "--diagnose", "--uninstall"))
            and gy_log.ENABLED
        ):
            gy_log.event("install", "failed", exc=exc)
        sys.exit(f"光颜安装程序终止，{exc}")
