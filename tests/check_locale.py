"""Reproduce the legacy zh_CN startup and verify the worker/host path protocol."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main(samples):
    env = {k: v for k, v in os.environ.items() if not k.startswith("LC_")}
    env.update(LANG="zh_CN", LANGUAGE="zh_CN:zh", OPENBLAS_NUM_THREADS="1")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        # Ensure the module search path has non-ASCII bytes even on CI.
        plugin = base / "光颜"
        plugin.mkdir()
        for module in ROOT.glob("*.py"):
            shutil.copyfile(module, plugin / module.name)
        for directory in ("lib", "models"):
            (plugin / directory).symlink_to(ROOT / directory, target_is_directory=True)
        album = base / "旅行 照片"
        album.mkdir()
        source = album / "样张 ' 01.jpg"
        original = (samples / "portrait.jpg").read_bytes()
        source.write_bytes(original)
        job = base / "job"
        job.mkdir()
        shutil.copyfile(source, job / "input.png")
        for i, mode in enumerate(("quick", "reuse")):
            cmd = [sys.executable, "-I", "-B"]
            if i:
                env["LC_ALL"] = "C.UTF-8"
                cmd.extend(["-X", "utf8"])
            # First invocation matches a panel loaded before the bugfix.
            cmd.extend([plugin / "main.py", job, source, mode, "2"])
            subprocess.run(cmd, env=env, check=True, timeout=90)
            output = source.with_name("样张 ' 01-光颜" + ("-2" if i else "") + ".png")
            assert (job / "result").read_bytes() == os.fsencode(output)
            assert output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            assert not (job / "error").exists()
            assert source.read_bytes() == original
            (job / "result").unlink()
        print("Locale: legacy zh_CN and explicit UTF-8 both saved exact non-ASCII paths.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
