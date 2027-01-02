"""GTK 3 prompts, imported only when a newer version is available."""

from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk


def confirm(current: str, latest: str, notes: str) -> bool:
    if not Gtk.init_check()[0]:
        return False
    dialog = Gtk.MessageDialog(
        title="光颜 · 发现新版本",
        message_type=Gtk.MessageType.QUESTION,
        text=f"将光颜从 {current} 更新到 {latest}？",
    )
    try:
        detail = "从 GitHub 的 TurboRadiator/darktable-guangyan 下载，保留原安装和本地数据。"
        if notes:
            detail += "\n\n更新说明\n" + " ".join(notes.split())
        dialog.format_secondary_text(detail)
        dialog.add_button("暂不更新", Gtk.ResponseType.CANCEL)
        dialog.add_button("立即更新", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        return dialog.run() == Gtk.ResponseType.ACCEPT
    finally:
        dialog.destroy()


def install(action):
    """Keep GTK responsive until the worker has finished switching versions."""
    window = Gtk.Window(title="光颜 · 正在更新", deletable=False, default_width=360)
    window.connect("delete-event", lambda *_: True)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=20)
    box.add(Gtk.Label(label="正在下载并安装更新，完成后将继续打开光颜。"))
    bar = Gtk.ProgressBar()
    box.add(bar)
    window.add(box)
    window.show_all()
    loop = GLib.MainLoop()

    def pulse():
        bar.pulse()
        return True

    timer = GLib.timeout_add(90, pulse)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(action)
            task.add_done_callback(lambda _: GLib.idle_add(loop.quit))
            loop.run()
            return task.result()
    finally:
        GLib.source_remove(timer)
        window.destroy()


def failed(message: str):
    dialog = Gtk.MessageDialog(
        title="光颜 · 更新未完成",
        message_type=Gtk.MessageType.WARNING,
        text="更新未完成，将继续使用当前版本",
    )
    try:
        dialog.format_secondary_text(message)
        dialog.add_button("继续", Gtk.ResponseType.OK)
        dialog.run()
    finally:
        dialog.destroy()
