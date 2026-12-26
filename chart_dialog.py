"""Use an independent zoomable view of the unedited darktable render."""

import numpy as np
from canvas import Canvas, Gtk
import chart
import calibration


class ChartDialog:
    def __init__(self, parent, preview, full, camera):
        self.full = full
        self.points = []
        self.record = None
        self.dialog = Gtk.Dialog(title="24 色卡标定", transient_for=parent, modal=True)
        self.dialog.add_button("取消", Gtk.ResponseType.CANCEL)
        self.accept = self.dialog.add_button("保存到本机", Gtk.ResponseType.OK)
        self.accept.set_sensitive(False)
        content = self.dialog.get_content_area()
        content.set_border_width(12)
        content.set_spacing(8)
        top = Gtk.Box(spacing=10)
        name = Gtk.Label(label=camera, xalign=0)
        name.set_ellipsize(3)
        top.pack_start(name, True, True, 0)
        self.version = Gtk.ComboBoxText()
        self.version.append("2014", "X-Rite 24 · 2014 年 11 月起")
        self.version.append("2000", "X-Rite 24 · 2014 年 11 月前")
        self.version.set_active(0)
        self.version.connect("changed", self.update)
        top.add(self.version)
        undo = Gtk.Button(label="撤回一点")
        undo.connect("clicked", self.undo)
        top.add(undo)
        content.add(top)
        content.add(
            Gtk.Label(
                label="依次点四个色块中心   ① 深肤色   ② 蓝绿   ③ 黑   ④ 白     ·     滚轮放大，中键平移",
                xalign=0,
            )
        )
        self.view = Canvas(preview, None)
        self.view.connect("button-press-event", self.click)
        self.view.connect_after("draw", self.draw)
        self.view.set_size_request(480, 240)
        width, height = parent.get_size()
        self.dialog.set_default_size(min(width - 40, 940), min(height - 20, 715))
        content.pack_start(self.view, True, True, 0)
        self.note = Gtk.Label(xalign=0)
        self.note.set_line_wrap(True)
        self.note.set_max_width_chars(65)
        content.add(self.note)
        content.add(
            Gtk.Label(
                label="保存会替换该机型上次的个人色卡，取消工作台不会撤回这次保存。", xalign=0
            )
        )
        self.update()

    def undo(self, *_):
        if self.points:
            self.points.pop()
        self.update()

    def click(self, widget, event):
        if event.button != 1 or len(self.points) == 4:
            return False
        self.view.down = None
        uv = widget.uv(event)
        if all(0 <= v < 1 for v in uv):
            self.points.append(uv)
            self.update()
        return True

    def draw(self, w, cr):
        x, y, width, height = w.area(w.photo)
        cr.set_line_width(1.7)
        if len(self.points) == 4:
            try:
                for a, b in chart.centers(self.points):
                    cr.set_source_rgba(0.6, 1, 0.84, 0.95)
                    cr.arc(x + a * width, y + b * height, 4, 0, 6.284)
                    cr.stroke()
            except ValueError:
                pass
        for i, (a, b) in enumerate(self.points):
            cx, cy = x + a * width, y + b * height
            cr.set_source_rgb(1, 0.73, 0.39)
            cr.new_path()
            cr.arc(cx, cy, 9, 0, 6.284)
            cr.stroke()
            cr.move_to(cx + 10, cy - 8)
            cr.set_font_size(15)
            cr.show_text(str(i + 1))
        return False

    def update(self, *_):
        self.view.queue_draw()
        self.record = None
        self.accept.set_sensitive(False)
        if len(self.points) < 4:
            self.note.set_text(
                f"已选 {len(self.points)} / 4。请使用白平衡正确、照明均匀的 RAW 色卡照片。"
            )
            return
        try:
            values = chart.sample(self.full, self.points)
            version = self.version.get_active_id()
            fit = chart.fit(values, version)
            msg = (
                f"18 块彩色三折验证 · 平均 ΔE00   原图 {fit['before']:.2f}"
                f"   只校色 {fit['chroma']['after']:.2f}   含灰阶 {fit['chart']['after']:.2f}"
            )
            if not any(calibration.allowed(fit, m) for m in ("chart", "chroma")):
                raise ValueError(msg + "。两种模式均未降低色差，不保存。")
            self.record = {"version": version, "rgb": values.tolist()}
            self.note.set_text(msg + "。请确认 24 个圆点均落在色块中心。")
            self.accept.set_sensitive(True)
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.note.set_text(str(exc))

    def run(self):
        try:
            self.dialog.show_all()
            return self.record if self.dialog.run() == Gtk.ResponseType.OK else None
        finally:
            self.dialog.destroy()
