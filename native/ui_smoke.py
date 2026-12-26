"""Start the real GTK editor on a synthetic gradient, without touching a catalog."""

from pathlib import Path
import tempfile
import sys
import traceback

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
if sys.platform in ("win32", "darwin"):
    from native.runtime import prepare_environment

    prepare_environment()
else:
    sys.path.insert(1, str(root / "lib"))
from gy_locale import configure_locale

configure_locale()
from studio import Gtk, GLib, Studio
import profiles
import numpy as np
from vision import Analysis
import gy_log


def smoke(config):
    if not Gtk.init_check()[0]:
        print("::warning::No graphical session. The GTK window test did not run.")
        return
    gy_log.setup(config)
    gy_log.event("editor", "begin")
    y, x = np.mgrid[0:256, 0:384]
    frame = np.stack([x * 159, y * 257, (x + y) * 95], axis=-1).astype("u2")
    empty = Analysis([], [], np.zeros(x.shape, "u1"))
    s = Studio(frame, empty, 1, config / "prefs.json", "CANON / EOS 5D")
    failures = []

    def on_error(*info):
        traceback.print_exception(*info)
        failures.append(info[0].__name__)
        Gtk.main_quit()

    sys.excepthook = on_error

    def exercise():
        s.nav["输入标定"].set_active(True)
        assert s.fit and s.fit["chart"]["after"] < s.fit["before"]
        s.replace({"input_mode": "chroma"})
        s.nav["唇颊与牙齿"].set_active(True)
        s.nav["胶片与相机"].set_active(True)
        for i, group in enumerate(profiles.collections().values()):
            s.group_menu.set_active(i)
            assert all(key in s.profile_thumbs for key in group)
        s.choose_profile("h3d_ccd")
        assert "h3d_ccd" in profiles.collections()[s.collection]
        s.choose_profile("film_kodak_portra_400")
        assert s.params["profile"] == "film_kodak_portra_400" and s.group_menu.get_active() == 0
        GLib.timeout_add(100, complete)
        return False

    def complete():
        if not s.commit.get_sensitive():
            return True
        assert s.output["depth"] == 16
        s.accept()
        return False

    def expired():
        failures.append("preview timeout")
        Gtk.main_quit()
        return False

    GLib.timeout_add_seconds(45, expired)
    GLib.timeout_add(200, exercise)
    Gtk.main()
    s.pool.shutdown()
    assert not failures and s.result and s.result["profile"] == "film_kodak_portra_400", failures
    print("GTK studio opened, browsed all collections, rendered and accepted a 16-bit preview.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(tmp))
