"""One opt-in update per invocation, before the first photo is exported.

The base Lua launcher and this small bootstrap stay in the original installation.
Install versioned snapshots beside it, never run git, install scripts or pip.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import gy_log
from gy_paths import BASE, SLOTS

REPO = "TurboRadiator/darktable-guangyan"
MANIFEST = f"https://raw.githubusercontent.com/{REPO}/main/release.json"
ARCHIVE = f"https://codeload.github.com/{REPO}/zip/refs/heads/main"
PREFIX = "darktable-guangyan-main/"
MAX_BYTES = 32 * 1024 * 1024
DIGEST = re.compile(r"[a-f0-9]{64}")
RUNTIME = re.compile(
    r"(?:[a-z][a-z0-9_]*\.py|guangyan\.(?:lua|config)|sources\.json|"
    r"native/(?:__init__\.py|runtime\.py|environment\.yml|requirements\.txt)|"
    r"color_data/[a-z0-9_-]+\.(?:json|rgb16))"
)
REQUIRED = {
    "guangyan.lua", "guangyan.config", "main.py", "gy_job.py", "gy_paths.py", "gy_log.py",
    "gy_update.py", "gy_update_ui.py", "engine.py", "vision.py", "studio.py", "profiles.py",
    "sources.json", "native/runtime.py", "native/requirements.txt", "native/environment.yml",
    "color_data/index.json",
}


class Incompatible(Exception):
    pass


def number(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", version):
        raise ValueError("invalid version")
    return tuple(map(int, version.split(".")))


def parse(data):
    item = json.loads(data)
    if not isinstance(item, dict):
        raise ValueError("invalid release")
    number(item["version"])
    if not DIGEST.fullmatch(item["sha256"]):
        raise ValueError("invalid digest")
    if not isinstance(item["notes"], str) or len(item["notes"]) > 280:
        raise ValueError("invalid release notes")
    return item


def fingerprint(files):
    """Cover both the exact set of runtime paths and their contents."""
    if not REQUIRED.issubset(files):
        raise ValueError("incomplete runtime")
    digest = hashlib.sha256()
    for name in sorted(files):
        data = files[name]
        if not name.endswith(".rgb16"):
            data = data.replace(b"\r\n", b"\n")
        digest.update(name.encode("ascii") + b"\0" + hashlib.sha256(data).digest())
    return digest.hexdigest()


def compatible(base, files):
    guards = ["sources.json"]
    if sys.platform in ("win32", "darwin"):
        guards += ["native/requirements.txt", "native/environment.yml"]
    for name in guards:
        if (base / name).read_bytes().replace(b"\r\n", b"\n") != files[name].replace(b"\r\n", b"\n"):
            raise Incompatible()


def unpack(data, release):
    files = {}
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            if not entry.filename.startswith(PREFIX):
                raise ValueError("unexpected archive root")
            name = entry.filename[len(PREFIX):]
            if not RUNTIME.fullmatch(name):
                continue  # never extract docs, tools, models or arbitrary paths
            total += entry.file_size
            if (total > MAX_BYTES or name in files or stat.S_ISLNK(entry.external_attr >> 16)
                    or Path(name).stem.upper() in {"AUX", "CON", "NUL", "PRN"}):
                raise ValueError("invalid runtime file")
            files[name] = archive.read(entry)
    if fingerprint(files) != release["sha256"]:
        raise ValueError("release changed during download")
    version = re.search(rb'^VERSION = "([0-9.]+)"\r?$', files["gy_log.py"], re.M)
    if not version or version[1].decode("ascii") != release["version"]:
        raise ValueError("version mismatch")
    for name, data in files.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
    return files


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(url, limit, timeout):
    deadline = time.monotonic() + timeout
    request = urllib.request.Request(url, headers={"User-Agent": "Guangyan-Updater"})
    # Only the two public HTTPS endpoints above. Do not follow redirects.
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=min(timeout, 8)) as stream:
        data = bytearray()
        while len(data) <= limit and time.monotonic() < deadline:
            chunk = stream.read(min(limit + 1 - len(data), 65536))
            if not chunk:
                return bytes(data)
            data.extend(chunk)
    raise ValueError("download incomplete or over limit")


def latest(timeout=2.5):
    # Resolver timeouts can exceed socket timeouts. Never hold the editor
    # waiting for DNS. This is a separate, short-lived launch process.
    result = []

    def check():
        try:
            result.append(parse(download(MANIFEST, 4096, timeout)))
        except Exception as exc:
            gy_log.event("update", "offline", exc=exc)

    worker = threading.Thread(target=check, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        gy_log.event("update", "timeout")
    return result[0] if result else None


def active(base):
    slots = base / SLOTS
    if slots.is_symlink() or not (slots / "current").is_file():
        return None
    try:
        key = (slots / "current").read_text(encoding="ascii").strip()
        if not DIGEST.fullmatch(key):
            raise ValueError("invalid pointer")
        folder = slots / key
        if folder.is_symlink():
            raise ValueError("invalid folder")
        release = parse((folder / "release.json").read_bytes())
        if number(release["version"]) <= number(gy_log.VERSION):
            return None
        files = {}
        for file in folder.rglob("*"):
            name = file.relative_to(folder).as_posix()
            if file.is_symlink():
                raise ValueError("linked file")
            if RUNTIME.fullmatch(name):
                files[name] = file.read_bytes()
        if key != release["sha256"] or fingerprint(files) != key:
            raise ValueError("incomplete update")
        compatible(base, files)
        return release
    except Exception as exc:
        gy_log.event("update", "fallback", exc=exc)
        return None


def install(base, release):
    files = unpack(download(ARCHIVE, MAX_BYTES, 60), release)
    compatible(base, files)
    slots = base / SLOTS
    if slots.is_symlink():
        raise ValueError("invalid update folder")
    slots.mkdir(mode=0o700, exist_ok=True)
    key = release["sha256"]
    with tempfile.TemporaryDirectory(dir=slots) as tmp:
        stage = Path(tmp) / "runtime"
        stage.mkdir()
        for name, data in files.items():
            dest = stage / name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(data)
        (stage / "release.json").write_text(json.dumps(release), encoding="utf-8")
        current = active(base)
        if current and number(current["version"]) >= number(release["version"]):
            return current
        target = slots / key
        if target.exists() or target.is_symlink():
            # Never overwrite an unknown or locally edited tree. After an
            # interrupted pointer switch an identical staged tree is reusable.
            if target.is_symlink() or any(p.is_symlink() for p in target.rglob("*")):
                raise ValueError("unexpected update folder")
            for path in stage.rglob("*"):
                if path.is_file() and (target / path.relative_to(stage)).read_bytes() != path.read_bytes():
                    raise ValueError("update folder collision")
        else:
            stage.rename(target)
        pointer = Path(tmp) / "current"
        pointer.write_text(key, encoding="ascii")
        os.replace(pointer, slots / "current")
    return release


def prompts():
    if sys.platform in ("win32", "darwin"):
        from native.runtime import prepare_environment

        prepare_environment()
    from gy_locale import configure_locale

    configure_locale()
    import gy_update_ui

    return gy_update_ui


def choose(base, config):
    current = active(base)
    version = current["version"] if current else gy_log.VERSION
    if (config / "guangyan-no-update").exists() or os.environ.get("GUANGYAN_NO_UPDATE") == "1":
        gy_log.event("update", "disabled")
        return current
    release = latest()
    if not release:
        return current
    if number(release["version"]) <= number(version):
        gy_log.event("update", "current")
        return current
    try:
        ui = prompts()
        if not ui.confirm(version, release["version"], release["notes"]):
            gy_log.event("update", "declined")
            return current
        try:
            updated = ui.install(lambda: install(base, release))
            gy_log.event("update", "installed")
            return updated
        except Exception as exc:
            gy_log.event("update", "failed", exc=exc)
            ui.failed(
                "新版需要更新运行环境。请按 README 手动更新并重新运行安装器。"
                if isinstance(exc, Incompatible) else
                "请检查网络连接和插件目录的写入权限。下载或校验失败时不会替换当前版本。"
            )
    except Exception as exc:
        gy_log.event("update", "dialog_failed", exc=exc)
    return current


if __name__ == "__main__":
    job, config = map(Path, sys.argv[1:])
    gy_log.setup(config, job.name.removeprefix("guangyan-"))
    chosen = choose(BASE, config)
    if chosen:
        (job / "active").write_text(chosen["sha256"], encoding="ascii")
