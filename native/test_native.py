"""Portable, standard-library-only tests. No real Python environments are installed."""

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from native import runtime, setup  # noqa: E402


class NativeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "相片 & test" / "darktable"

    def test_architecture(self):
        for system, machine, macos, result in [
            ("win32", "AMD64", "", "windows-x64"),
            ("darwin", "arm64", "15.0", "macos-arm64"),
            ("win32", "ARM64", "", None),
            ("darwin", "arm64", "13.2", None),
            ("darwin", "x86_64", "15.0", None),
            ("linux", "x86_64", "", None),
        ]:
            with (
                self.subTest(system=system, machine=machine),
                patch.object(sys, "platform", system),
                patch.object(runtime.platform, "machine", return_value=machine),
                patch.object(runtime.platform, "mac_ver", return_value=(macos, (), "")),
            ):
                if result:
                    self.assertEqual(runtime.target(), result)
                else:
                    with self.assertRaises(RuntimeError):
                        runtime.target()

    def test_bundled_libraries_and_toolkit(self):
        for windows in (True, False):
            prefix = self.root / ("中文 windows" if windows else "中文 mac")
            home = prefix / "Library" if windows else prefix
            lib = prefix / ("Library/lib" if windows else "lib/perl5/site_perl")
            perl = prefix / ("Library/bin/perl.exe" if windows else "bin/perl")
            script = prefix / "bin/exiftool"
            lcms = prefix / ("Library/bin/lcms2.dll" if windows else "lib/liblcms2.2.dylib")
            cache = home / "lib/gdk-pixbuf-2.0/2.10.0/loaders.cache"
            with (
                patch.object(sys, "prefix", str(prefix)),
                patch.object(sys, "platform", "win32" if windows else "darwin"),
            ):
                with self.assertRaises(RuntimeError):
                    runtime.exiftool_command()
                with self.assertRaises(RuntimeError):
                    runtime.lcms_library()
                for path in (perl, lib / "Image/ExifTool.pm", script, lcms, cache):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.touch()
                self.assertEqual(
                    runtime.exiftool_command(), [str(perl), "-I", str(lib), str(script)]
                )
                self.assertEqual(runtime.lcms_library(), str(lcms))
            orig = dict(
                PATH="external",
                GI_TYPELIB_PATH="foreign",
                GTK_PATH="foreign",
                GDK_PIXBUF_MODULE_FILE="foreign",
                GDK_BACKEND="x11",
            )
            env = runtime._environment(prefix, windows, orig)
            self.assertEqual(env["PATH"].split(os.pathsep)[0], str(home / "bin"))
            self.assertEqual(env["GI_TYPELIB_PATH"], str(home / "lib/girepository-1.0"))
            self.assertEqual(env["GDK_PIXBUF_MODULE_FILE"], str(cache))
            self.assertNotIn("GTK_PATH", env)
            self.assertNotIn("GDK_BACKEND", env)
            self.assertEqual(runtime._environment(prefix, windows, env), env)
            self.assertEqual(orig["GI_TYPELIB_PATH"], "foreign")

    def test_install_update_and_read_only(self):
        for windows in (True, False):
            prefix = self.root / ("guangyan win" if windows else "guangyan mac")
            python = prefix / ("python.exe" if windows else "bin/python")

            def create_env(cmd, **kwargs):
                self.assertTrue(kwargs["check"])
                self.assertNotIn("shell", kwargs)
                if "create" in cmd:
                    (prefix / "conda-meta").mkdir(parents=True)
                    (prefix / "conda-meta/history").touch()
                    python.parent.mkdir(parents=True, exist_ok=True)
                    python.touch()

            with (
                patch.object(subprocess, "run", side_effect=create_env) as run,
                redirect_stdout(io.StringIO()),
            ):
                setup.run(prefix, windows, self.config, None, False)
                self.assertEqual(run.call_count, 4)
                self.assertIn("create", run.call_args_list[0].args[0])
                self.assertIn("--require-hashes", run.call_args_list[1].args[0])
                self.assertTrue((prefix / setup.OWNER).is_file())
                setup.run(prefix, windows, self.config, None, False)
                self.assertIn("update", run.call_args_list[4].args[0])
                for mode in ("--verify", "--diagnose", "--uninstall", "--offline"):
                    run.reset_mock()
                    read_only = self.config / mode
                    setup.run(
                        prefix,
                        windows,
                        read_only,
                        None if mode == "--offline" else mode,
                        mode == "--offline",
                    )
                    run.assert_called_once()
                    argv = run.call_args.args[0]
                    self.assertEqual(
                        argv[0], sys.executable if mode == "--uninstall" else str(python)
                    )
                    self.assertEqual(argv[-4:], ["--native", "--config", str(read_only), mode])
                    self.assertEqual(read_only.exists(), mode == "--offline")
                (prefix / setup.OWNER).unlink()
                run.reset_mock()
                with self.assertRaises(RuntimeError):
                    setup.run(prefix, windows, self.config, None, False)
                run.assert_not_called()

    def test_failed_install_keeps_user_paths_out_of_log(self):
        prefix = self.root / "private"
        with (
            patch.object(
                subprocess,
                "run",
                side_effect=subprocess.CalledProcessError(9, ["conda", str(prefix)]),
            ),
            redirect_stdout(io.StringIO()),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            setup.run(prefix, True, self.config, None, False)
        data = (self.config / "guangyan.log").read_text(encoding="utf-8")
        self.assertIn("failed", data)
        self.assertIn("conda", data)
        self.assertNotIn("private", data)
        self.assertNotIn(self.root.name, data)
        self.assertFalse((self.config / "luarc").exists())

    def test_wheel_lock(self):
        lock = (setup.HERE / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("--require-hashes", lock)
        self.assertIn("--only-binary=:all:", lock)
        lines = [
            s
            for s in lock.replace(chr(92) + "\n", "").splitlines()
            if s and not s.startswith(("#", "--"))
        ]
        self.assertGreaterEqual(len(lines), 19)
        for line in lines:
            self.assertRegex(line, r"^[\w.-]+==[\w.]+(?:\s+--hash=sha256:[0-9a-f]{64})+$")
        for pkg in ("mediapipe", "numpy", "opencv-contrib-python", "pillow"):
            matched = next(line for line in lines if line.startswith(pkg + "=="))
            self.assertEqual(len(re.findall("sha256:", matched)), 2)


if __name__ == "__main__":
    unittest.main()
