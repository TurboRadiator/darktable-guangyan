"""Resolve native resources from the worker's Python, never from darktable's GTK."""

import os
from pathlib import Path
import platform
import sys


# DLL directory handles must survive for the lifetime of the Python process.
_DLLS = []
_READY = False


def target():
    """Only enable platforms with a complete matching set of binary wheels."""
    machine = platform.machine().lower()
    if sys.platform == "win32" and machine in ("amd64", "x86_64") and sys.maxsize > 2**32:
        return "windows-x64"
    if sys.platform == "darwin" and machine == "arm64":
        if int(platform.mac_ver()[0].split(".")[0]) < 15:
            raise RuntimeError("此环境需要 macOS 15 或更高版本。")
        return "macos-arm64"
    raise RuntimeError("原生版支持 Windows x64 或 Apple 芯片 Mac。请使用对应架构的 Miniforge。")


def _layout(prefix, windows):
    home = prefix / "Library" if windows else prefix
    bins = [home / "bin"]
    if windows:
        bins.extend([prefix / "bin", prefix / "Scripts", prefix])
    return home, bins


def _environment(prefix, windows, inherited):
    """Undo toolkit variables inherited from a bundled darktable application."""
    home, bins = _layout(prefix, windows)
    env = inherited.copy()
    for key in (
        "GTK_PATH",
        "GTK_MODULES",
        "GTK_IM_MODULE_FILE",
        "GTK_DATA_PREFIX",
        "GTK_EXE_PREFIX",
        "GDK_PIXBUF_MODULE_FILE",
        "GDK_PIXBUF_MODULEDIR",
        "GDK_BACKEND",
        "GIO_MODULE_DIR",
        "GIO_EXTRA_MODULES",
        "FONTCONFIG_PATH",
        "FONTCONFIG_FILE",
        "PERL5LIB",
        "PERL5OPT",
        "DYLD_LIBRARY_PATH",
        "DYLD_FALLBACK_LIBRARY_PATH",
        "DYLD_INSERT_LIBRARIES",
    ):
        env.pop(key, None)
    paths = [str(p) for p in bins]
    paths.extend(p for p in env.get("PATH", "").split(os.pathsep) if p and p not in paths)
    env.update(
        PATH=os.pathsep.join(paths),
        GI_TYPELIB_PATH=str(home / "lib/girepository-1.0"),
        GTK_DATA_PREFIX=str(home),
        GTK_EXE_PREFIX=str(home),
        XDG_DATA_DIRS=str(home / "share"),
        GSETTINGS_SCHEMA_DIR=str(home / "share/glib-2.0/schemas"),
        GSETTINGS_BACKEND="memory",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="2",
    )
    for key, file in (
        ("GDK_PIXBUF_MODULE_FILE", "lib/gdk-pixbuf-2.0/2.10.0/loaders.cache"),
        ("GTK_IM_MODULE_FILE", "lib/gtk-3.0/3.0.0/immodules.cache"),
        ("FONTCONFIG_FILE", "etc/fonts/fonts.conf"),
    ):
        if (home / file).is_file():
            env[key] = str(home / file)
    return env


def prepare_environment():
    global _READY
    if _READY:
        return
    prefix = Path(sys.prefix)
    windows = target() == "windows-x64"
    home, bins = _layout(prefix, windows)
    env = _environment(prefix, windows, os.environ)
    for key in set(os.environ) - set(env):
        os.environ.pop(key, None)
    for key, value in env.items():
        if os.environ.get(key) != value:
            os.environ[key] = value
    if windows:
        for directory in bins[:2]:
            if directory.is_dir():
                _DLLS.append(os.add_dll_directory(str(directory)))
    try:
        import gi

        # Typelibs reference libraries by basename. A Finder launch doesn't
        # activate Conda or initialize DYLD_FALLBACK_LIBRARY_PATH.
        repo = gi.Repository.get_default()
        repo.prepend_library_path(str(home / ("bin" if windows else "lib")))
        repo.prepend_search_path(env["GI_TYPELIB_PATH"])
    except (ImportError, ValueError, OSError, AttributeError) as exc:
        raise RuntimeError(f"Gtk 运行环境加载失败，请重新运行原生安装程序。{exc}") from exc
    _READY = True


def _exiftool_command(prefix, windows):
    # The conda-forge Windows package ships a Perl script and a .bat wrapper.
    # Run the script directly through Perl so cmd.exe never parses a file name.
    script = prefix / "bin/exiftool"
    if windows:
        perl = prefix / "Library/bin/perl.exe"
        lib = prefix / "Library/lib"
    else:
        perl = prefix / "bin/perl"
        lib = prefix / "lib/perl5/site_perl"
    if not (perl.is_file() and script.is_file() and (lib / "Image/ExifTool.pm").is_file()):
        raise RuntimeError("ExifTool 或 Perl 缺失，请在光颜原生环境中重新安装 exiftool。")
    return [str(perl), "-I", str(lib), str(script)]


def exiftool_command():
    return _exiftool_command(Path(sys.prefix), sys.platform == "win32")


def lcms_library():
    name = "Library/bin/lcms2.dll" if sys.platform == "win32" else "lib/liblcms2.2.dylib"
    lib = Path(sys.prefix) / name
    if not lib.is_file():
        raise RuntimeError("未找到 LittleCMS 2，无法进行 16 位 ICC 转换。")
    return str(lib)
