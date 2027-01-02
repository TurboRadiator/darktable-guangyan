"""Start the real GTK editor on a synthetic gradient, without touching a catalog."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
import os
import tempfile
import threading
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
from studio import Gtk, GLib, Gdk, Studio
import geometry
import profiles
import numpy as np
from vision import Analysis
import gy_log
from main import locate_photo
import gy_update_ui


def check_update_dialogs():
    response = Gtk.ResponseType
    note = "更新 <b>滤镜</b> & 修复预览"
    run = Gtk.MessageDialog.run

    def answer(dialog):
        assert not dialog.props.secondary_use_markup and note in dialog.props.secondary_text
        if dialog.props.message_type == Gtk.MessageType.QUESTION:
            assert dialog.get_default_widget().get_label() == "暂不更新"
            assert "TurboRadiator/darktable-guangyan" in dialog.props.secondary_text
            assert dialog.get_widget_for_response(response.ACCEPT).get_label() == "立即更新"
        GLib.idle_add(dialog.response, choice)
        return run(dialog)

    with patch.object(Gtk.MessageDialog, "run", answer):
        for choice in (response.CANCEL, response.DELETE_EVENT, response.ACCEPT):
            accepted = gy_update_ui.confirm("0.5.9", "0.5.10", note)
            assert accepted is (choice == response.ACCEPT)
        choice = response.OK
        gy_update_ui.failed(note)

    ready = threading.Event()

    def download():
        assert threading.current_thread() is not threading.main_thread()
        assert ready.wait(5), "GTK loop blocked during installation"
        return "installed"

    GLib.timeout_add(150, ready.set)
    assert gy_update_ui.install(download) == "installed"
    error = OSError("test failure")

    def fail():
        raise error

    try:
        gy_update_ui.install(fail)
    except OSError as exc:
        assert exc is error
    else:
        raise AssertionError("Update error was swallowed")
    print("Explicit update consent, plain text, responsive download and failure handling passed.")


def check_source_recovery(folder):
    """Drive the GTK responses without relying on a connected card."""
    original = folder / "离线 ' 原片.ARW"
    chosen = folder / "chosen"
    response = Gtk.ResponseType
    with patch.object(Gtk.MessageDialog, "run", side_effect=[response.APPLY, response.CANCEL]):
        locate_photo(folder, original)
    assert not chosen.exists()
    original.write_bytes(b"test")
    with patch.object(Gtk.MessageDialog, "run", return_value=response.APPLY):
        locate_photo(folder, original)
    assert chosen.read_bytes() == os.fsencode(original)
    chosen.unlink()
    other = folder / "本机照片.jpg"
    original.rename(other)
    with (
        patch.object(Gtk.MessageDialog, "run", return_value=response.YES),
        patch.object(Gtk.FileChooserDialog, "run", return_value=response.ACCEPT),
        patch.object(Gtk.FileChooserDialog, "get_filename", return_value=str(other)),
    ):
        locate_photo(folder, original)
    assert chosen.read_bytes() == os.fsencode(other) and not original.exists()
    print("Unavailable original, cancel, retry and explicit local input passed.")


def check_jaw_editor(s):
    s.nav["面部重塑"].set_active(True)
    s.jaw_toggle.clicked()
    c = s.canvas
    c.focus_jaws()
    original = c.jaws["1"]
    assert len(original) == 13
    x, y, w, h = c.area(c.photo)
    u, v = original[5]

    def event(dy):
        return SimpleNamespace(x=x + u * w, y=y + (v + dy) * h, button=1)

    count = len(s.history)
    c.press(c, event(0))
    for offset in (0.01, 0.02, 0.03):
        c.move(c, event(offset))
    c.release(c, event(0.03))
    assert len(s.history) == count + 1 and c.jaws["1"][5][1] > v + 0.029
    s.undo()
    assert c.jaws["1"] == original and "jaw_points" not in s.params
    s.redo()
    s.save_style()
    assert "jaw_points" not in json.loads(s.prefs.read_text(encoding="utf-8"))
    double = event(0.03)
    double.type = Gdk.EventType.DOUBLE_BUTTON_PRESS
    c.press(c, double)
    c.release(c, double)
    assert c.jaws["1"] == original
    s.undo()
    assert s.jaw_reset.get_sensitive()

    def control(name):
        for row in s.panel.get_children():
            children = row.get_children() if isinstance(row, Gtk.Box) else [row]
            for item in children:
                if isinstance(item, Gtk.Button) and item.get_label().startswith(name):
                    return item
        raise AssertionError(name)

    control("试用组合").clicked()
    assert s.params["double_chin"] == 35 and s.params["chin_fat"] == 65
    edits = s.params["jaw_points"]
    control("完整预览").clicked()
    assert s.jaw_full and not c.jaws and not s.jaw_focus.get_sensitive()
    control("仅淡化重影").clicked()
    assert s.jaw_full and not c.jaws and s.params["jaw_tone_only"]
    assert s.params["double_chin"] == 35 and s.params["chin_fat"] == 65
    s.save_style()
    saved = json.loads(s.prefs.read_text(encoding="utf-8"))
    assert saved["jaw_tone_only"] and "jaw_points" not in saved
    control("完整预览").clicked()
    assert c.jaws == edits and s.jaw_focus.get_sensitive()
    s.undo()
    assert not control("仅淡化重影").get_active() and c.jaws == edits
    s.undo()
    assert s.params["double_chin"] == 70 and not s.params.get("chin_fat")
    assert s.params["jaw_points"] == edits
    s.jaw_reset.clicked()
    assert c.jaws["1"] == original and s.params["double_chin"] == 70
    s.jaw_toggle.clicked()
    assert not c.jaws
    s.replace({"smooth": 20})
    control("仅淡化重影").clicked()
    assert s.params == {"smooth": 20, "double_chin": 70, "jaw_tone_only": True}
    s.undo()
    assert s.params == {"smooth": 20} and not control("仅淡化重影").get_active()
    s.redo()
    assert control("仅淡化重影").get_active()
    s.reset_group()
    assert s.params == {"smooth": 20} and not control("仅淡化重影").get_active()
    s.load_style()
    assert control("仅淡化重影").get_active() and s.params == saved
    control("仅淡化重影").clicked()
    assert s.params == {"double_chin": 35, "chin_fat": 65}
    assert control("AI 非皮肤保护").get_active()
    control("AI 非皮肤保护").clicked()
    assert s.params["protect_skin"] is False and control("背景保护").get_active()
    s.nav["肤质精修"].set_active(True)
    assert not control("AI 非皮肤保护").get_active()
    s.undo()
    assert control("AI 非皮肤保护").get_active()
    s.redo()
    assert not control("AI 非皮肤保护").get_active()
    s.reset_group()
    assert "protect_skin" not in s.params and control("AI 非皮肤保护").get_active()
    s.nav["面部重塑"].set_active(True)
    assert control("AI 非皮肤保护").get_active()
    c.fit()
    print("Jaw handles, tone-only mode, zoom, drag, undo, redo, preset privacy and resets passed.")


def smoke(config):
    if not Gtk.init_check()[0]:
        print("::warning::No graphical session. The GTK window test did not run.")
        return
    gy_log.setup(config)
    check_update_dialogs()
    check_source_recovery(config)
    gy_log.event("editor", "begin")
    y, x = np.mgrid[0:256, 0:384]
    frame = np.stack([x * 159, y * 257, (x + y) * 95], axis=-1).astype("u2")
    face = np.full((478, 2), 0.5, "f")
    face[[10, 17, 33, 263, 234, 454]] = [
        [0.5, 0.1], [0.5, 0.6], [0.4, 0.4], [0.6, 0.4], [0.3, 0.45], [0.7, 0.45]
    ]
    u = np.linspace(-0.2, 0.2, 13)
    face[geometry.JAW_IDS] = np.column_stack((0.5 + u, 0.78 - 3 * u ** 2))
    analysis = Analysis([face], [], np.full(x.shape, 3, "u1"))
    s = Studio(frame, analysis, 1, config / "prefs.json", "CANON / EOS 5D")
    s.replace({"double_chin": 70})
    failures = []

    def on_error(*info):
        traceback.print_exception(*info)
        failures.append(info[0].__name__)
        Gtk.main_quit()

    sys.excepthook = on_error

    def exercise():
        check_jaw_editor(s)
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
