"""Install with Miniforge base Python. Never pip-install into that base interpreter."""

import argparse
from contextlib import nullcontext
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import gy_log  # noqa: E402
from install import default_config  # noqa: E402
from native.runtime import _environment, target  # noqa: E402

FLAGS = ["-I", "-B", "-X", "utf8"]
OWNER = ".guangyan-runtime-04"


def location(windows):
    if windows:
        return default_config("win32").parent / "Guangyan" / "runtime-04"
    return Path.home() / ".local/share/guangyan/runtime-04"


def commands(prefix, windows, config, mode, offline):
    """Build argv lists only. No shell is used for installation or verification."""
    python = str(prefix / ("python.exe" if windows else "bin/python"))
    base = [sys.executable, *FLAGS]
    env_python = [python, *FLAGS]
    if not (mode or offline):
        operation = "update" if prefix.exists() else "create"
        yield (
            "conda",
            base
            + [
                "-m",
                "conda",
                "env",
                operation,
                "--prefix",
                str(prefix),
                "--file",
                str(HERE / "environment.yml"),
            ],
        )
        yield (
            "pip",
            env_python
            + [
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "install",
                "--require-hashes",
                "--only-binary=:all:",
                "-r",
                str(HERE / "requirements.txt"),
            ],
        )
        yield "pip-check", env_python + ["-m", "pip", "--isolated", "check"]
    launcher = base if mode == "--uninstall" else env_python
    flags = ([mode] if mode else []) + (["--offline"] if offline else [])
    yield (
        "plugin",
        launcher + [str(ROOT / "install.py"), "--native", "--config", str(config), *flags],
    )


def run(prefix, windows, config, mode, offline):
    fresh = not prefix.exists()
    if mode != "--uninstall" and (
        prefix.is_symlink() or getattr(prefix, "is_junction", lambda: False)()
    ):
        raise RuntimeError("拒绝使用链接的运行环境。")
    if mode != "--uninstall" and not fresh:
        if not (prefix / OWNER).is_file() or not (prefix / "conda-meta/history").is_file():
            if mode == "--diagnose":
                gy_log.setup(config)
                print(gy_log.report(), flush=True)
            raise RuntimeError(f"运行环境目录不完整或不属于光颜，未覆盖。{prefix}")
    if not mode:
        gy_log.setup(config)
    for step, argv in commands(prefix, windows, config, mode, offline):
        env = os.environ.copy()
        if step == "conda":
            # A double-click has not activated the Miniforge base environment.
            if windows:
                base = Path(sys.executable).parent
                env["PATH"] = os.pathsep.join(
                    [
                        str(base / "Library/bin"),
                        str(base / "Scripts"),
                        str(base),
                        env.get("PATH", ""),
                    ]
                )
            env["CONDA_ALWAYS_YES"] = "true"
        elif mode != "--uninstall":
            if not Path(argv[0]).is_file():
                if mode == "--diagnose":
                    gy_log.setup(config)
                    print(gy_log.report(), flush=True)
                raise RuntimeError("找不到光颜 Python 环境。请先无参数运行本系统安装入口。")
            env = _environment(prefix, windows, env)
        print(f"Guangyan / {step}", flush=True)
        with gy_log.stage(step) if not mode else nullcontext():
            subprocess.run(argv, env=env, check=True)
            if step == "conda" and fresh:
                (prefix / OWNER).touch(exist_ok=False)


def main():
    parser = argparse.ArgumentParser(description="在独立的原生 Python 环境安装光颜。")
    parser.add_argument("--config", type=Path, help="指定 darktable 配置目录")
    parser.add_argument("--offline", action="store_true", help="用已经安装的环境离线挂接")
    selection = parser.add_mutually_exclusive_group()
    for flag in ("--verify", "--diagnose", "--uninstall"):
        selection.add_argument(flag, dest="mode", action="store_const", const=flag)
    args = parser.parse_args()
    windows = target() == "windows-x64"
    config = (args.config or default_config(sys.platform)).expanduser().absolute()
    run(location(windows), windows, config, args.mode, args.offline)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(f"安装步骤失败，退出代码 {exc.returncode}。请查看上方消息或使用 --diagnose。")
    except (OSError, RuntimeError) as exc:
        sys.exit(f"光颜安装中止。{exc}")
