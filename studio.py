"""Darktable companion editor, local previews with coalesced renders."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import json, time, sys
import gy_log
from canvas import Gtk, Gdk, GLib, Canvas, pixbuf
import engine as E
import profiles
import calibration
from engine import skin, filters, geometry, layout, collage
from vision import scaled

GROUPS = {
    "一键预设": [],
    **skin.GROUPS,
    **geometry.GROUPS,
    "输入标定": [],
    "胶片与相机": [("lut_strength", "模拟强度", 0, 100, 100)],
    "滤镜": [("strength", "滤镜强度", 0, 100, 80)],
    **filters.GROUPS,
    "局部画笔": [],
    **layout.GROUPS,
    **collage.GROUPS,
}
CHOICES = {**layout.CHOICES, **collage.CHOICES}
DEFAULTS = {k: d for rows in GROUPS.values() for k, _, _, _, d in rows}
assert len(DEFAULTS) == sum(map(len, GROUPS.values()))
NAV = [
    ("快速开始", ["一键预设", "输入标定", "胶片与相机", "滤镜", "局部画笔"]),
    ("人像精修", skin.GROUPS),
    ("塑形与体态", geometry.GROUPS),
    ("色彩与光影", filters.GROUPS),
    ("构图与创作", list(layout.GROUPS) + ["拼图"]),
]
CSS = b"""
window, .panel, viewport, scrolledwindow {background:#20232a;color:#e9e9ee;}
label {font-size:14px;color:#eaebef;}
button, entry {background:#30343e;color:#f6f7fa;border:1px solid #3c414c;box-shadow:none;
    text-shadow:none; border-radius:7px; padding:6px 10px; min-height:20px;}
button:hover {background:#414957;}
button:checked, .select {background:#344f50;border:1px solid #68caba;}
button.go {background:#8cdecc;border-color:#8cdecc;}
button.go label {color:#112928;font-weight:bold;}
button:disabled label {color:#777e8e;}
button.nav {background:none;border-color:transparent;padding:5px 13px;}
button.nav:hover {background:#2d333b;}
button.nav:checked {background:#334a4c;}
button.nav:checked label, .accent {color:#93e5d4;}
.head {font-weight:bold;font-size:18px;}
.note {color:#adb3c2;font-size:13px;}
.section {color:#8997a9;font-size:12px; font-weight:bold; margin-top:10px; margin-bottom:3px;}
.bar {background:#272b33;}
scale {padding:6px;}
scale trough {background:#424956; min-height:4px;}
scale highlight {background:#83d6c6;}
scale slider {min-width:13px;min-height:13px;background:#d6fff5;border-color:#b4eee0;}
separator {background:#353b45;}
"""


def style(w, cls):
    w.get_style_context().add_class(cls)
    return w


def label(text, cls=None):
    item = Gtk.Label(label=text, xalign=0)
    if cls:
        style(item, cls)
    return item


def box(vertical=False, space=6, margin=0):
    return Gtk.Box(orientation=int(vertical), spacing=space, margin=margin)


def button(text, action, cls=None):
    b = Gtk.Button(label=text)
    if cls:
        style(b, cls)
    b.connect("clicked", lambda *_: action())
    return b


def combo(items, idx, onchange):
    w = Gtk.ComboBoxText()
    for name in items:
        w.append_text(name)
    w.set_active(idx)
    w.connect("changed", lambda obj: onchange(obj.get_active()))
    return w


def scroll(container):
    s = Gtk.ScrolledWindow()
    s.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    s.add(container)
    return s


class Studio:
    def __init__(self, rgb, analysis, count, prefs, camera="", full=None):
        self.camera = camera
        self.full = rgb if full is None else full
        self.fit, self.fit_source = calibration.resolve(camera, prefs.parent)
        self.thumb_mode = None
        self.rgb, self.a, self.prefs, self.count = rgb, analysis, prefs, count
        self.result = None
        self.params = dict(E.NATURAL) if analysis.faces else {}
        self.output = {"fmt": "png", "depth": rgb.itemsize * 8, "quality": 95, "metadata": True}
        self.history = []
        self.future = []
        self.last = (None, 0)
        self.closed = False
        self.ticket = 0
        self.timer = 0
        self.running = False
        self.pending = False
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.power = 75
        self.color = [255, 228, 165]
        self.page = "一键预设"
        self.jaw_editing = False
        self.jaw_full = False
        self.collection = None
        self.last_profile = None
        self.profile_thumbs = {}
        self.window = Gtk.Window(title="光颜   /   darktable 人像工作台")
        monitor = (
            Gdk.Display.get_default().get_primary_monitor()
            or Gdk.Display.get_default().get_monitor(0)
        )
        area = monitor.get_workarea()
        self.window.set_default_size(min(1250, area.width - 22), min(805, area.height - 56))
        self.window.set_position(Gtk.WindowPosition.CENTER)
        self.window.connect("destroy", self.close)
        self.window.connect("key-press-event", self.key)
        self.window.connect("key-release-event", self.key_up)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, 650)
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        root = box(True, 0)
        self.window.add(root)
        bar = style(box(False, 9), "bar")
        bar.set_border_width(12)
        root.pack_start(bar, False, False, 0)
        bar.add(style(label("  光颜   /   人像工作台", "head"), "accent"))
        bar.pack_start(
            label(f"  {len(analysis.faces)} 张脸   ·   {len(analysis.poses)} 个姿态", "note"),
            True,
            True,
            0,
        )
        self.undo_b = button("撤销", self.undo)
        self.redo_b = button("重做", self.redo)
        self.support_button = button("诊断日志", self.diagnostics)
        self.support_button.set_tooltip_text("查看、复制或保存本机诊断记录")
        bar.add(self.support_button)
        bar.add(self.undo_b)
        bar.add(self.redo_b)
        bar.add(button("全部重置", lambda: self.replace({})))
        self.export_button = button(f"PNG {rgb.itemsize * 8} 位  ▾", self.options)
        self.export_button.set_tooltip_text("选择 JPG、TIFF 或 PNG，设置质量与原片元数据")
        bar.add(self.export_button)
        bar.add(button("取消", self.window.destroy))
        self.commit = button(
            "保存副本" if count == 1 else f"同步保存 {count} 张", self.accept, "go"
        )
        bar.add(self.commit)
        body = box(False, 0)
        root.pack_start(body, True, True, 0)
        nav = box(True, 2, 10)
        self.nav = {}
        for head, pages in NAV:
            nav.add(label("   " + head, "section"))
            for name in pages:
                b = style(Gtk.ToggleButton(label=name), "nav")
                b.get_child().set_xalign(0)
                b.connect("clicked", self.choose, name)
                self.nav[name] = b
                nav.add(b)
        pane = scroll(nav)
        pane.set_size_request(160, 0)
        body.pack_start(pane, False, False, 0)
        center = box(True, 0)
        body.pack_start(center, True, True, 0)
        self.canvas = Canvas(rgb, self.stroke)
        self.canvas.set_size_request(285, 280)
        center.pack_start(self.canvas, True, True, 0)
        strip = box(False, 5, 8)
        center.pack_end(strip, False, False, 0)
        self.status = label("准备预览", "note")
        self.status.set_ellipsize(3)
        strip.pack_start(self.status, True, True, 0)
        strip.add(button("−", lambda: self.canvas.magnify(0.8)))
        strip.add(button("适应", self.canvas.fit))
        strip.add(button("＋", lambda: self.canvas.magnify(1.25)))
        self.split = Gtk.ToggleButton(label="分屏")
        self.split.connect("toggled", self.toggle_compare)
        strip.add(self.split)
        original = Gtk.Button(label="按住看原图")
        original.connect("pressed", lambda *_: self.before(True))
        original.connect("released", lambda *_: self.before(False))
        strip.add(original)
        right = box(True, 9, 13)
        right.set_size_request(295, 0)
        body.pack_end(right, False, False, 0)
        self.target = combo(
            ["全部人物", "最大人脸"]
            + [f"第 {i + 1} 张脸 · 从左到右" for i in range(len(analysis.faces))],
            0,
            lambda i: self.set("target", 0 if i == 0 else (-1 if i == 1 else i - 1)),
        )
        self.target.set_sensitive(bool(analysis.faces))
        right.add(self.target)
        header = box()
        self.head = label("", "head")
        header.pack_start(self.head, True, True, 0)
        header.add(button("重置此组", self.reset_group))
        right.add(header)
        right.add(Gtk.Separator())
        self.panel = box(True, 10, 3)
        self.scroller = scroll(self.panel)
        right.pack_start(self.scroller, True, True, 0)
        self.refreshing = False
        self.nav[self.page].set_active(True)
        self.build()
        self.window.show_all()
        self.schedule()

    def diagnostics(self):
        report = gy_log.report()
        dialog = Gtk.Dialog(title="光颜 · 诊断日志", transient_for=self.window, modal=True)
        dialog.set_default_size(710, 430)
        panel = dialog.get_content_area()
        panel.set_border_width(14)
        panel.set_spacing(9)
        panel.add(label("本机诊断记录  ·  UTC", "head"))
        panel.add(label("仅记录版本、处理阶段、耗时和错误类型。不会上传照片或日志。", "note"))
        location = label(str(gy_log.logfile()), "note")
        location.set_ellipsize(2)
        location.set_selectable(True)
        location.set_tooltip_text(str(gy_log.logfile()))
        panel.add(location)
        view = Gtk.TextView(
            editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR
        )
        buf = view.get_buffer()
        buf.set_text(report)
        panel.pack_start(scroll(view), True, True, 0)
        state = label("复制和导出只包含诊断字段，省略本地路径及原始错误文本。", "note")
        state.set_ellipsize(3)
        panel.add(state)
        dialog.add_button("复制", 1)
        dialog.add_button("保存文本", 2)
        dialog.add_button("关闭", Gtk.ResponseType.CLOSE)
        dialog.show_all()
        view.scroll_to_iter(buf.get_end_iter(), 0, True, 0, 1.0)
        while True:
            response = dialog.run()
            if response == 1:
                clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                clipboard.set_text(report, -1)
                clipboard.store()
                state.set_text("诊断记录已复制")
            elif response == 2:
                dlg = Gtk.FileChooserDialog(
                    title="选择诊断记录保存目录",
                    transient_for=dialog,
                    action=Gtk.FileChooserAction.SELECT_FOLDER,
                )
                dlg.add_buttons("取消", Gtk.ResponseType.CANCEL, "保存到此处", Gtk.ResponseType.OK)
                folder = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
                dlg.destroy()
                if folder:
                    dest = Path(folder) / time.strftime("guangyan-%Y%m%d-%H%M%S.txt")
                    try:
                        with dest.open("x", encoding="utf-8") as file:
                            file.write(report)
                        state.set_text("已保存 " + dest.name)
                    except OSError as exc:
                        state.set_text("无法保存  ·  " + str(exc))
            else:
                break
        dialog.destroy()

    def options(self):
        dlg = Gtk.Dialog(title="保存副本", transient_for=self.window, modal=True)
        dlg.add_buttons("取消", Gtk.ResponseType.CANCEL, "确定", Gtk.ResponseType.OK)
        pane = box(True, 12, 18)
        dlg.get_content_area().add(pane)
        pane.add(label("输出格式  ·  sRGB", "head"))
        formats = [("png", 16), ("jpg", 8), ("tiff", 16), ("png", 8), ("tiff", 8)]
        if self.rgb.itemsize == 1:
            formats = formats[1:2] + formats[3:]
        quality = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 60, 100, 1)
        quality.set_value(self.output["quality"])
        quality.set_digits(0)
        idx = formats.index((self.output["fmt"], self.output["depth"]))
        fmt = combo(
            [
                f"{kind.upper()}  ·  {depth} 位  ·  " + ("4:4:4" if kind == "jpg" else "无损")
                for kind, depth in formats
            ],
            idx,
            lambda i: quality.set_sensitive(formats[i][0] == "jpg"),
        )
        quality.set_sensitive(formats[idx][0] == "jpg")
        pane.add(fmt)
        pane.add(label("JPG 质量"))
        pane.add(quality)
        meta = Gtk.CheckButton(label="保留原片元数据（含 GPS 位置）")
        meta.set_active(self.output["metadata"])
        pane.add(meta)
        pane.add(label("公开分享前可关闭此项，避免泄露位置和设备信息。", "note"))
        pane.add(label("保留兼容的相机、镜头、曝光、时间和版权等字段。", "note"))
        pane.add(label("副本与原片同目录，重名时自动编号。", "note"))
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            target, depth = formats[fmt.get_active()]
            self.output = dict(
                fmt=target,
                depth=depth,
                quality=round(quality.get_value()),
                metadata=meta.get_active(),
            )
            self.export_button.set_label(f"{target.upper()} {depth} 位  ▾")
        dlg.destroy()

    def before(self, flag):
        self.canvas.original = flag
        self.canvas.queue_draw()

    def toggle_compare(self, btn):
        self.canvas.compare = btn.get_active()
        self.canvas.queue_draw()
        self.status.set_text(
            "分屏 · 拖动分隔线" if self.canvas.compare else "本地预览  ·  保存时按原图重算"
        )

    def key_up(self, _, e):
        if e.keyval == Gdk.KEY_space:
            self.before(False)

    def key(self, _, e):
        if isinstance(self.window.get_focus(), Gtk.Entry):
            return False
        if e.keyval == Gdk.KEY_Escape and self.jaw_editing:
            self.jaw_toggle.set_active(False)
            return True
        if e.keyval == Gdk.KEY_space:
            self.before(True)
            return True
        if (
            e.state & Gdk.ModifierType.CONTROL_MASK
            or sys.platform == "darwin"
            and e.state & (Gdk.ModifierType.META_MASK | Gdk.ModifierType.MOD2_MASK)
        ):
            if e.keyval in (Gdk.KEY_z, Gdk.KEY_Z):
                (self.redo if e.state & Gdk.ModifierType.SHIFT_MASK else self.undo)()
                return True
            if e.keyval == Gdk.KEY_y:
                self.redo()
                return True
            if e.keyval == Gdk.KEY_s and self.commit.get_sensitive():
                self.accept()
                return True
        return False

    def choose(self, b, name):
        if self.refreshing:
            return
        self.refreshing = True
        for n, w in self.nav.items():
            w.set_active(n == name)
        self.refreshing = False
        if name != self.page:
            refresh = self.jaw_editing or self.page == "局部画笔" or name == "局部画笔"
            self.jaw_editing = False
            self.jaw_full = False
            self.canvas.set_jaws({}, None)
            self.page = name
            self.canvas.tool = 0
            self.split.set_sensitive(name != "局部画笔")
            self.build()
            self.scroller.get_vadjustment().set_value(0)
            if refresh:
                self.schedule()

    def note(self, text):
        l = label(text, "note")
        l.set_line_wrap(True)
        l.set_max_width_chars(23)
        l.set_line_wrap_mode(2)
        self.panel.add(l)

    def set(self, key, value):
        if self.refreshing:
            return
        now = time.monotonic()
        if self.last[0] != key or now - self.last[1] > 0.55:
            self.push()
        self.last = key, now
        self.params[key] = value
        if key == "target" and self.page == "面部重塑":
            self.refresh_jaws()
        self.schedule(live=key in geometry.JAW_KEYS and self.jaw_editing)

    def push(self):
        self.history = (self.history + [deepcopy(self.params)])[-45:]
        self.future = []
        self.last = None, 0

    def replace(self, p):
        self.push()
        self.params = deepcopy(p)
        self.sync()

    def sync(self):
        self.refreshing = True
        self.canvas.set_jaws({}, None)
        t = self.params.get("target", 0)
        self.target.set_active(0 if t == 0 else (1 if t == -1 else t + 1))
        self.refreshing = False
        self.build()
        self.schedule()

    def undo(self):
        if self.history:
            self.future.append(self.params)
            self.params = self.history.pop()
            self.last = None, 0
            self.sync()

    def redo(self):
        if self.future:
            self.history.append(self.params)
            self.params = self.future.pop()
            self.last = None, 0
            self.sync()

    def reset_group(self):
        keys = {k for k, *_ in GROUPS[self.page]} | set(CHOICES.get(self.page, {}))
        keys.update(
            {
                "一键预设": list(self.params),
                "输入标定": ["input_mode"],
                "滤镜": ["look"],
                "胶片与相机": ["profile", "cube_path"],
                "肤质精修": ["protect_skin"],
                "面部重塑": ["protect_bg", "protect_skin", "jaw_points", "jaw_tone_only"],
                "文字与贴纸": ["sticker", "caption"],
                "换背景与追色": ["palette", "background"],
                "局部画笔": ["strokes"],
                "拼图": ["tiles"],
            }.get(self.page, [])
        )
        self.replace({k: v for k, v in self.params.items() if k not in keys})

    def stroke(self, tool, radius, pts):
        if not tool or self.page != "局部画笔":
            return
        self.push()
        self.params.setdefault("strokes", []).append([tool, radius, self.power, pts, self.color])
        self.schedule()

    def save_style(self):
        style = {
            k: v
            for k, v in self.params.items()
            if k
            not in (
                "input_mode",
                "_input_fit",
                "target",
                "strokes",
                "jaw_points",
                "_jaws",
                "sticker",
                "background",
                "caption",
                "tiles",
                "cube_path",
            )
        }
        if style.get("backdrop") == 5:
            style.pop("backdrop")
        try:
            E.write_json(self.prefs, style)
            self.status.set_text("已保存个人配方")
        except OSError as err:
            self.status.set_text(str(err))

    def load_style(self):
        try:
            self.apply_style(json.loads(self.prefs.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            self.status.set_text("请先保存个人配方")

    def apply_style(self, p):
        p = {
            k: v
            for k, v in p.items()
            if k not in ("input_mode", "_input_fit", "jaw_points", "_jaws", "strokes")
        }
        preserve = {
            k: v
            for k, v in self.params.items()
            if k in ("target", "strokes", "input_mode", "jaw_points")
        }
        self.replace({**p, **preserve})

    def pick(self, key):
        dialog = Gtk.FileChooserDialog(
            title="选择本地图片", transient_for=self.window, action=Gtk.FileChooserAction.OPEN
        )
        dialog.add_buttons("取消", Gtk.ResponseType.CANCEL, "打开", Gtk.ResponseType.OK)
        if key == "tiles":
            dialog.set_select_multiple(True)
        ok = dialog.run() == Gtk.ResponseType.OK
        path = dialog.get_filename()
        paths = dialog.get_filenames()
        dialog.destroy()
        if ok and key == "tiles" and paths:
            self.replace({**self.params, key: paths[:8]})
            return
        if ok and path:
            try:
                data = E.read(path)
                p = {**self.params, key: layout.palette(data) if key == "palette" else path}
                if key == "background":
                    p["backdrop"] = 5
                self.replace(p)
            except Exception as e:
                self.status.set_text(str(e))

    def choose_profile(self, key="", path=""):
        update = {k: v for k, v in self.params.items() if k not in ("cube_path", "profile")}
        if path:
            update["cube_path"] = path
            # An exported cube already contains its original strength.
            update["lut_strength"] = 100
        elif key:
            update["profile"] = key
        self.replace(update)

    def cube_dialog(self, save=False, input_only=False):
        action = Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN
        dlg = Gtk.FileChooserDialog(
            title="导出 sRGB 3D LUT" if save else "导入 sRGB 3D LUT",
            transient_for=self.window,
            action=action,
        )
        dlg.add_buttons(
            "取消", Gtk.ResponseType.CANCEL, "导出" if save else "导入", Gtk.ResponseType.OK
        )
        filetype = Gtk.FileFilter()
        filetype.set_name("3D LUT · .cube")
        filetype.add_pattern("*.cube")
        filetype.add_pattern("*.CUBE")
        filetype.add_pattern("*.Cube")
        dlg.add_filter(filetype)
        if save:
            key = "input-" + self.params["input_mode"] if input_only else self.params.get("profile")
            dlg.set_current_name("Guangyan-" + (key or "sRGB") + ".cube")
            dlg.set_do_overwrite_confirmation(True)
        filename = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        if not filename:
            return
        try:
            path = Path(filename)
            if save:
                # GTK confirmed overwrites for the selected name only.
                if path.suffix.lower() != ".cube":
                    path = Path(filename + ".cube")
                    if path.exists():
                        raise ValueError("同名 .cube 已存在，请选择新名称")
                if input_only:
                    import lut3d

                    data = calibration.table(self.fit, self.params["input_mode"])
                    lut3d.save_cube(path, data, title="Guangyan input sRGB D65")
                else:
                    profiles.export(path, self.params)
                self.status.set_text("已导出 " + path.name)
            else:
                profiles.table({"cube_path": filename})
                self.choose_profile(path=filename)
        except Exception as e:
            gy_log.event("lut_export" if save else "lut_load", "failed", exc=e)
            self.status.set_text(str(e))
            self.status.set_tooltip_text(str(e))

    def calibrate(self):
        from chart_dialog import ChartDialog

        record = ChartDialog(self.window, self.rgb, self.full, self.camera).run()
        if record:
            try:
                E.write_json(
                    calibration.profile_path(self.prefs.parent, self.camera),
                    {**record, "camera": self.camera},
                )
                self.fit, self.fit_source = calibration.resolve(self.camera, self.prefs.parent)
                self.profile_thumbs.clear()
                self.replace({**self.params, "input_mode": "off"})
                self.status.set_text("色卡已保存，请选择校正方式")
            except OSError as err:
                gy_log.event("input_store", "failed", exc=err)
                self.status.set_text("无法保存标定文件，请检查配置目录")

    def input_panel(self):
        self.note(self.camera or "未识别 RAW 机型")
        self.note(self.fit_source)
        mode = self.params.get("input_mode", "off")
        create = button("从当前照片标定 24 色卡", self.calibrate)
        create.set_sensitive(bool(self.camera))
        self.panel.add(create)
        self.note("darktable 已显影并转换到 sRGB。可在套用滤镜前额外校正。")
        for key, title in calibration.MODES.items():
            b = button(
                title + ("   ✓" if mode == key else ""),
                lambda k=key: self.replace({**self.params, "input_mode": k}),
            )
            if key == mode:
                style(b, "select")
            b.set_sensitive(key == "off" or calibration.allowed(self.fit, key))
            self.panel.add(b)
        if calibration.allowed(self.fit, mode):
            self.panel.add(button("单独导出输入 .cube", lambda: self.cube_dialog(True, True)))
        if self.fit:
            self.note(
                f"18 块彩色三折验证 · 平均 ΔE00\n校正前   {self.fit['before']:.2f}"
                f"\n只校色   {self.fit['chroma']['after']:.2f}"
                f"\n含灰阶   {self.fit['chart']['after']:.2f}"
            )
            self.note("同一张色卡的估计，不代表其他光源和场景。没有降低色差的模式已禁用。")
        self.note("含灰阶会改变明暗，仅适用于同一光源、曝光和显影设置。个人色卡优先。")
        self.note("同步编辑时逐张读取机型。机型无匹配、JPEG、PNG 和 TIFF 跳过附加校正。")

    def profile_panel(self):
        p = self.params
        active = p.get("profile", "")
        external = p.get("cube_path")
        mode = p.get("input_mode", "off")
        if self.thumb_mode != mode:
            self.profile_thumbs.clear()
            self.thumb_mode = mode
        if mode != "off":
            self.note(
                calibration.MODES[mode]
                if calibration.allowed(self.fit, mode)
                else "当前图片未应用额外输入标定。"
            )
        row = box()
        row.pack_start(button("导入 .cube", self.cube_dialog), True, True, 0)
        save = button("导出 .cube", lambda: self.cube_dialog(True))
        save.set_sensitive(bool(active or external))
        row.pack_start(save, True, True, 0)
        self.panel.add(row)
        groups = profiles.collections()
        titles = list(groups)
        if self.collection not in groups or active and self.last_profile != active:
            self.collection = next(
                (title for title, items in groups.items() if active in items), titles[0]
            )
        self.last_profile = active

        def page(index):
            if index >= 0 and self.collection != titles[index]:
                self.collection = titles[index]
                self.build()
                self.scroller.get_vadjustment().set_value(0)

        self.group_menu = combo(
            [f"{t}   ·   {len(groups[t])}" for t in titles], titles.index(self.collection), page
        )
        self.panel.add(self.group_menu)
        self.slider(*GROUPS[self.page][0])
        current = next((items[active] for items in groups.values() if active in items), None)
        line = box()
        selected = label(Path(external).name if external else current or "原色", "accent")
        selected.set_ellipsize(3)
        selected.set_max_width_chars(17)
        line.pack_start(selected, True, True, 0)
        clear = button("关闭模拟", self.choose_profile)
        clear.set_sensitive(bool(active or external))
        line.add(clear)
        self.panel.add(line)
        if current:
            self.note(profiles.description(active))
            if active.startswith("cam_") and calibration.allowed(self.fit, mode):
                self.note("同拍拟合以默认显影为起点，额外输入标定可能改变效果。")
        elif external:
            self.note("外部色表仅在本次编辑和同步保存中生效。")
        mini = calibration.apply(scaled(self.rgb, 106), self.fit, mode)
        grid = Gtk.Grid(column_spacing=6, row_spacing=7, column_homogeneous=True)
        for idx, (key, name) in enumerate(groups[self.collection].items()):
            b = Gtk.Button()
            col = box(True, 4)
            if key not in self.profile_thumbs:
                try:
                    self.profile_thumbs[key] = pixbuf(profiles.apply(mini, {"profile": key}))
                except (ValueError, OSError) as exc:
                    gy_log.event("lut_thumbnail", "failed", exc=exc)
                    b.set_sensitive(False)
            if key in self.profile_thumbs:
                col.add(Gtk.Image.new_from_pixbuf(self.profile_thumbs[key]))
            short = {"imacon": "Imacon +15", "hasselblad": "H3D-39"}.get(key, name)
            title = label(short, "note")
            title.set_xalign(0.5)
            title.set_max_width_chars(14)
            title.set_ellipsize(3)
            col.add(title)
            b.add(col)
            b.connect("clicked", lambda w, k=key: self.choose_profile(k))
            b.set_tooltip_text(name + "\n" + profiles.description(key))
            if active == key:
                style(b, "select")
            grid.attach(b, idx % 2, idx // 2, 1, 1)
        self.panel.add(grid)
        self.note("sRGB · D65。导出仅包含模拟与强度，输入标定不写入 .cube。")

    def slider(self, k, title, lo, hi, default, callback=None):
        value = self.params.get(k, default)
        col = box(True, 0)
        row = box()
        row.pack_start(label(title), True, True, 0)
        number = label(str(value), "accent")
        row.add(number)
        col.add(row)
        s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 1)
        s.set_value(value)
        s.set_draw_value(False)
        s.set_digits(0)
        s.set_tooltip_text("双击还原默认值")

        def change(w):
            v = round(w.get_value())
            number.set_text(str(v))
            if callback:
                callback(v)
            else:
                self.set(k, v)

        def reset(w, e):
            if e.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
                w.set_value(default)
                return True

        s.connect("button-press-event", reset)
        s.connect("value-changed", change)
        col.add(s)
        self.panel.add(col)
        return s

    def toggle_jaws(self, widget):
        self.jaw_editing = widget.get_active()
        self.jaw_full = False
        if self.jaw_editing:
            # Drop the old (possibly rotated or cropped) frame before hit testing.
            self.canvas.photo = self.canvas.source
        self.build()
        self.scroller.get_vadjustment().set_value(0)
        self.schedule()

    def toggle_jaw_preview(self, widget):
        self.jaw_full = widget.get_active()
        if not self.jaw_full:
            self.canvas.photo = self.canvas.source
        self.refresh_jaws()
        self.schedule()

    def toggle_jaw_tone(self, widget):
        # Start from zero in one undo step. Keep any existing strengths,
        # manual points and unrelated edits when switching modes.
        p = self.params.copy()
        if widget.get_active():
            p["jaw_tone_only"] = True
            if not any(p.get(k) for k in geometry.JAW_KEYS):
                p["double_chin"] = 70
        else:
            p.pop("jaw_tone_only", None)
        self.replace(p)

    def refresh_jaws(self):
        lines = E.jaw_lines(self.a, self.params)
        show = self.jaw_editing and not self.jaw_full
        self.canvas.set_jaws(lines if show else {}, self.drag_jaw)
        if self.jaw_editing:
            self.jaw_focus.set_sensitive(show)
            self.jaw_hide.set_sensitive(show)
        self.jaw_reset.set_sensitive(any(k in self.params.get("jaw_points", {}) for k in lines))

    def reset_jaws(self):
        visible = E.jaw_lines(self.a, self.params)
        edits = self.params.get("jaw_points", {})
        if not any(k in edits for k in visible):
            return
        self.push()
        for key in visible:
            edits.pop(key, None)
        if not edits:
            self.params.pop("jaw_points", None)
        self.refresh_jaws()
        self.schedule()

    def drag_jaw(self, phase, key, index, u, v):
        if not self.jaw_editing or key not in self.canvas.jaws:
            return
        if phase == "begin":
            self.push()  # One undo step for the whole drag.
            return
        if phase == "end":
            return
        line = self.canvas.jaws[key].copy()
        default = E.jaw_lines(self.a, self.params, automatic=True)[key]
        if phase == "reset":
            if line[index] == default[index]:
                return
            self.push()
            line[index] = default[index]
        else:
            line[index] = E.move_anchor(self.a.faces[int(key) - 1], self.a.size, line, index, (u, v))
        edits = self.params.setdefault("jaw_points", {})
        if line == default:
            edits.pop(key, None)
            if not edits:
                del self.params["jaw_points"]
        else:
            edits[key] = line
        self.refresh_jaws()
        self.schedule(live=True)

    def jaw_panel(self):
        row = box()
        self.jaw_toggle = Gtk.ToggleButton(label="编辑下颌线")
        self.jaw_toggle.set_active(self.jaw_editing)
        self.jaw_toggle.set_sensitive(bool(self.a.faces))
        self.jaw_toggle.connect("toggled", self.toggle_jaws)
        self.jaw_reset = button("重置锚点", self.reset_jaws)
        self.jaw_reset.set_tooltip_text("恢复所选人物的自动下颌线，保留强度")
        row.pack_start(self.jaw_toggle, True, True, 0)
        row.add(self.jaw_reset)
        self.panel.add(row)
        levels = {
            args[0]: self.slider(*args)
            for args in GROUPS[self.page]
            if args[0] in geometry.JAW_KEYS
        }
        tone = Gtk.CheckButton(label="仅淡化重影")
        tone.set_active(bool(self.params.get("jaw_tone_only")))
        tone.set_sensitive(bool(self.a.faces))
        tone.set_tooltip_text("两项都为 0 时，勾选会将减双下巴设为 70。其他塑形仍生效。")
        tone.connect("toggled", self.toggle_jaw_tone)
        self.panel.add(tone)
        self.note("勾选后，上面两项保留下颌形状，不压缩下巴和颈部。强度取两者较大值。其他塑形仍生效。")
        if self.jaw_editing:
            row = box()
            self.jaw_focus = button("定位下颌", self.canvas.focus_jaws)
            row.add(self.jaw_focus)
            self.jaw_hide = Gtk.Button(label="按住隐藏锚点")
            self.jaw_hide.connect("pressed", lambda *_: self.canvas.set_jaws({}, None))
            self.jaw_hide.connect("released", lambda *_: self.refresh_jaws())
            row.pack_start(self.jaw_hide, True, True, 0)
            self.panel.add(row)
            row = box()
            quick = button("减双下巴 70", lambda: levels["double_chin"].set_value(70))
            quick.set_tooltip_text("只将减双下巴设为 70，保留去除赘肉和其他调节")
            row.pack_start(quick, True, True, 0)
            pair = button(
                "试用组合",
                lambda: self.replace({**self.params, "double_chin": 35, "chin_fat": 65}),
            )
            pair.set_tooltip_text("减双下巴 35 · 去除赘肉 65")
            row.pack_start(pair, True, True, 0)
            self.panel.add(row)
            preview = Gtk.CheckButton(label="完整预览 · 叠加其他调节并隐藏锚点")
            preview.set_active(self.jaw_full)
            preview.connect("toggled", self.toggle_jaw_preview)
            self.panel.add(preview)
            self.note("取消完整预览可拖动锚点。金点对准下巴尖，双击还原单点。")
            self.note("「试用组合」设为 35 和 65。按 Esc 完成，保存时应用全部调节。")
            self.panel.add(button("完成编辑 · 查看完整效果", lambda: self.jaw_toggle.set_active(False)))
        else:
            self.note("默认模式下，减双下巴淡化褶皱，去除赘肉收紧较宽的隆起。")
            self.panel.add(Gtk.Separator())
        self.refresh_jaws()

    def build(self):
        for w in self.panel.get_children():
            w.destroy()
        self.head.set_text(self.page)
        p = self.params

        def file_row(text, key):
            row = box()
            row.pack_start(button(text, lambda: self.pick(key)), True, True, 0)
            if p.get(key):

                def clear():
                    opts = {k: v for k, v in p.items() if k != key}
                    if key == "background":
                        opts["backdrop"] = 0
                    self.replace(opts)

                row.add(button("移除", clear))
            self.panel.add(row)

        name = self.page
        if name == "输入标定":
            self.input_panel()
            self.panel.show_all()
            return
        if name == "胶片与相机":
            self.profile_panel()
            self.panel.show_all()
            return
        if name == "面部重塑":
            self.jaw_panel()
            if self.jaw_editing:
                self.panel.show_all()
                return
            protect = Gtk.CheckButton(label="背景保护")
            protect.set_active(p.get("protect_bg", True))
            protect.connect("toggled", lambda w: self.set("protect_bg", w.get_active()))
            self.panel.add(protect)
        if name in ("肤质精修", "面部重塑"):
            protect = Gtk.CheckButton(label="AI 非皮肤保护")
            protect.set_active(p.get("protect_skin", True))
            protect.connect("toggled", lambda w: self.set("protect_skin", w.get_active()))
            self.panel.add(protect)
            if name == "肤质精修":
                self.note("磨皮、匀肤和淡纹取样时跳过识别到的头发、配饰和背景。与面部重塑共用此开关。")
            else:
                self.note("开启背景保护时，AI 可让贴脸耳饰随脸颊整体移动。关闭 AI 可对比连续形变，也会切换肤质取样。")
        if name == "面部光影":
            self.note("补光覆盖整张脸。建议先调 10 至 25，再微调颧骨和鼻影。")
        if name == "唇颊与牙齿":
            self.note("以下组合只调整唇颊，保留其他修图设置。")
            row = box()
            for title, blush, tone, lip, lip_tone in [
                ("淡杏", 22, 35, 18, 24),
                ("豆沙", 16, -15, 28, -20),
                ("冷莓", 14, -45, 31, -48),
            ]:
                values = dict(blush=blush, blush_tone=tone, lip=lip, lip_tone=lip_tone)
                row.pack_start(
                    button(title, lambda v=values: self.replace({**self.params, **v})),
                    True,
                    True,
                    0,
                )
            self.panel.add(row)
        if name == "一键预设":
            self.note("选用配方后仍能逐项微调。新配方会替换当前调节，保留画笔、下颌锚点和选脸。")
            grid = Gtk.Grid(column_homogeneous=True, column_spacing=7, row_spacing=7)
            for i, (text, params) in enumerate(E.PRESETS.items()):
                b = button(text, lambda x=params: self.apply_style(x))
                if {k: v for k, v in p.items() if k not in ("target", "strokes", "jaw_points")} == params:
                    style(b, "select")
                grid.attach(b, i % 2, i // 2, 1, 1)
            self.panel.add(grid)
            self.panel.add(label("我的配方", "section"))
            self.panel.add(button("保存当前参数", self.save_style))
            self.panel.add(button("载入上次保存", self.load_style))
            self.note("保存在本机，不含笔迹、锚点、文字、图片和选脸。")
            if self.count > 1:
                self.note(f"已选 {self.count} 张。每张重新检测，画笔和手动锚点仅用于首张。")
            self.note("滚轮缩放，拖动平移。按空格看原图，Ctrl + Z 撤销。")
        if name in skin.GROUPS or name in geometry.GROUPS:
            if name in ("自动美体", "姿态优化"):
                self.note(
                    "仅调节识别清楚的部位。长腿效果更适合全身立姿。"
                    if self.a.poses
                    else "没有识别到可靠肩部，此组不会生效。"
                )
            elif not self.a.faces:
                self.note("未检测到人脸。脸部滑杆不会改变照片。")
            elif len(self.a.faces) > 1:
                self.note("按画面从左到右选脸。标为全图的选项会作用到所有人。")
        if name == "滤镜":
            self.panel.add(
                combo(
                    filters.LOOKS,
                    p.get("look", 0),
                    lambda i: self.replace({**self.params, "look": i}),
                )
            )
        if name == "局部画笔":
            self.split.set_active(False)
            self.note("在未裁剪画面上绘制，切换分组后恢复构图。中键平移，Ctrl + Z 撤销。")

            def tool(idx):
                self.canvas.tool = idx

            self.panel.add(combo(E.TOOLS, self.canvas.tool, tool))
            self.slider(
                "_size",
                "笔刷半径",
                3,
                180,
                self.canvas.radius,
                lambda x: setattr(self.canvas, "radius", x),
            )
            self.slider("_power", "力度", 1, 100, self.power, lambda x: setattr(self, "power", x))
            color = Gtk.ColorButton()
            color.set_rgba(Gdk.RGBA(*[v / 255 for v in self.color], 1))

            def set_color(w):
                c = w.get_rgba()
                self.color = [round(255 * q) for q in (c.red, c.green, c.blue)]

            color.connect("color-set", set_color)
            self.panel.add(label("涂鸦颜色"))
            self.panel.add(color)
            self.note("消除笔适合小污点。手动推脸从起点朝终点推，短距离分次操作更自然。")
        if name == "拼图":
            self.note("选 1 至 8 张附图，当前照片为主图。调色和美颜只作用于主图。")
            file_row("选择附图 · " + str(len(p.get("tiles", []))) + " 张", "tiles")
        if name == "换背景与追色":
            file_row("选择追色参考图", "palette")
            file_row("选择背景图", "background")
            self.note("追色匹配亮度和颜色分布。换背景使用人物分割，建议放大检查头发边缘。")
        if name == "文字与贴纸":
            entry = Gtk.Entry(placeholder_text="输入文字或水印", max_length=120)
            entry.set_text(p.get("caption", ""))
            entry.connect("changed", lambda e: self.set("caption", e.get_text()))
            self.panel.add(entry)
            file_row("添加图片贴纸", "sticker")
        for k, options in CHOICES.get(name, {}).items():
            self.panel.add(combo(options, p.get(k, 0), lambda idx, key=k: self.set(key, idx)))
        for args in GROUPS[name]:
            if args[0] not in geometry.JAW_KEYS:
                self.slider(*args)
        if name == "滤镜":
            if not hasattr(self, "thumbs"):
                mini = scaled(self.rgb, 92)
                self.thumbs = [
                    pixbuf(filters.apply(mini, dict(look=i, strength=95)))
                    for i in range(len(filters.LOOKS))
                ]
            grid = Gtk.Grid(column_spacing=6, row_spacing=7, column_homogeneous=True)
            for i, text in enumerate(filters.LOOKS):
                b = Gtk.Button()
                col = box(True, 4)
                col.add(Gtk.Image.new_from_pixbuf(self.thumbs[i]))
                t = label(text.split("·")[-1].strip(), "note")
                t.set_xalign(0.5)
                col.add(t)
                b.add(col)
                b.set_tooltip_text(text)
                b.connect("clicked", lambda w, n=i: self.replace({**self.params, "look": n}))
                if i == p.get("look", 0):
                    style(b, "select")
                grid.attach(b, i % 2, i // 2, 1, 1)
            self.panel.add(grid)
        self.panel.show_all()

    def schedule(self, live=False):
        self.undo_b.set_sensitive(bool(self.history))
        self.redo_b.set_sensitive(bool(self.future))
        self.commit.set_sensitive(False)
        if live:
            # Throttle rather than debounce: show completed frames while the
            # pointer moves and keep only the latest unrendered coordinates.
            if self.timer:
                return
            if self.running:
                self.pending = True
                return
        else:
            self.status.set_text("更新预览…")
        self.ticket += 1
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(16 if live else 75, self.start)

    def start(self):
        self.timer = 0
        if self.running:
            self.pending = True
            return False
        self.pending = False
        self.running = True
        if self.jaw_editing and not self.jaw_full:
            # Edit in detector coordinates. Keep the final recipe untouched
            # even if it includes other warps, rotation, or a full collage.
            keys = ("target", *geometry.JAW_KEYS, "jaw_points", "jaw_tone_only")
            p = deepcopy({k: self.params[k] for k in keys if k in self.params})
        else:
            p = deepcopy(self.params)
            p["_input_fit"] = self.fit
        if self.page == "局部画笔":
            for key in (
                "crop",
                "rotation",
                "mirror",
                "straighten_angle",
                "crop_zoom",
                "frame",
                "polaroid",
                "caption",
                "sticker",
                "tiles",
            ):
                p.pop(key, None)
        ticket = self.ticket
        future = self.pool.submit(E.render, self.rgb, self.a, p)
        future.add_done_callback(lambda f: GLib.idle_add(self.finish, ticket, f))
        return False

    def finish(self, ticket, f):
        if self.closed:
            return False
        self.running = False
        if ticket == self.ticket:
            try:
                result = f.result()
            except Exception as e:
                gy_log.event("preview", "failed", exc=e)
                self.status.set_text("预览失败 · " + str(e))
                self.status.set_tooltip_text(str(e))
            else:
                self.canvas.update(result)
                self.commit.set_sensitive(not self.pending)
                self.status.set_text(
                    "完整预览  ·  已叠加全部调节" if self.jaw_full
                    else "下颌预览  ·  仅显示下颌两项" if self.jaw_editing
                    else "分屏 · 拖动分隔线" if self.canvas.compare
                    else "本地预览  ·  保存时按原图重算"
                )
        if self.pending and not self.timer:
            self.start()
        return False

    def close(self, *_):
        self.closed = True
        if self.timer:
            GLib.source_remove(self.timer)
        Gtk.main_quit()

    def accept(self):
        if not self.commit.get_sensitive():
            return
        self.result = {**self.params, "_export": dict(self.output)}
        self.window.destroy()


def edit(rgb, a, count, prefs, camera="", full=None):
    studio = Studio(rgb, a, count, prefs, camera, full)
    Gtk.main()
    studio.pool.shutdown()
    return studio.result
