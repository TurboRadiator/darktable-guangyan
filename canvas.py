"""Interactive GTK 3 image viewport. Brush coordinates refer to the unframed image."""

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib
import numpy as np


def pixbuf(rgb):
    from rgbio import to8

    rgb = to8(rgb)
    h, w = rgb.shape[:2]
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(rgb.tobytes()), GdkPixbuf.Colorspace.RGB, False, 8, w, h, 3 * w
    )


class Canvas(Gtk.DrawingArea):
    def __init__(self, rgb, callback):
        super().__init__()
        self.source = self.photo = pixbuf(rgb)
        self.callback = callback
        self.original = self.compare = False
        self.split = 0.5
        self.zoom = 1.0
        self.offset = np.zeros(2)
        self.tool = 0
        self.radius = 35
        self.points = []
        self.down = None
        self.loc = None
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.SMOOTH_SCROLL_MASK
        )
        self.connect("draw", self.draw_image)
        self.connect("button-press-event", self.press)
        self.connect("button-release-event", self.release)
        self.connect("motion-notify-event", self.move)
        self.connect("scroll-event", self.scroll)
        self.connect("leave-notify-event", self.leave)

    def update(self, rgb):
        self.photo = pixbuf(rgb)
        self.queue_draw()

    def leave(self, *_):
        self.loc = None
        self.queue_draw()

    def fit(self):
        self.zoom = 1.0
        self.offset[:] = 0
        self.queue_draw()

    def magnify(self, factor):
        old = self.zoom
        self.zoom = min(8, max(1, self.zoom * factor))
        self.offset *= self.zoom / old
        if self.zoom == 1.0:
            self.offset[:] = 0
        self.queue_draw()

    def scroll(self, widget, e):
        up = e.direction == Gdk.ScrollDirection.UP or (
            e.direction == Gdk.ScrollDirection.SMOOTH and e.delta_y < 0
        )
        self.magnify(1.16 if up else 1 / 1.16)
        return True

    def area(self, pb):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        s = self.zoom * min(max(1, w - 32) / pb.get_width(), max(1, h - 32) / pb.get_height())
        fw, fh = s * pb.get_width(), s * pb.get_height()
        extent = np.maximum(0, (np.array([fw, fh]) - [w, h]) / 2 + 16)
        x, y = np.clip(self.offset, -extent, extent)
        return ((w - fw) / 2 + x, (h - fh) / 2 + y, fw, fh)

    def draw_image(self, widget, c):
        c.set_source_rgb(0.059, 0.066, 0.079)
        c.paint()

        def paint(pb):
            x, y, w, h = self.area(pb)
            c.save()
            c.translate(x, y)
            c.scale(w / pb.get_width(), h / pb.get_height())
            Gdk.cairo_set_source_pixbuf(c, pb, 0, 0)
            c.paint()
            c.restore()

        paint(self.source if self.original else self.photo)
        x, y, w, h = self.area(self.photo)
        if self.compare and not self.original:
            s = x + w * self.split
            c.save()
            c.rectangle(0, 0, s, self.get_allocated_height())
            c.clip()
            c.set_source_rgb(0.059, 0.066, 0.079)
            c.paint()
            paint(self.source)
            c.restore()
            c.set_source_rgba(1, 1, 1, 0.9)
            c.rectangle(s - 1, y, 2, h)
            c.fill()
            c.arc(s, y + h / 2, 6, 0, 6.284)
            c.fill()
        if self.tool and self.loc:
            c.set_source_rgba(1, 0.85, 0.66, 0.97)
            c.set_line_width(1.4)
            c.arc(*self.loc, min(w, h) * self.radius / 1000, 0, 6.284)
            c.stroke()
            if self.points:
                for a, b in self.points:
                    c.line_to(x + a * w, y + b * h)
                c.stroke()
        return False

    def uv(self, e):
        x, y, w, h = self.area(self.photo)
        return ((e.x - x) / w, (e.y - y) / h)

    def press(self, widget, e):
        if e.button not in (1, 2):
            return
        self.down = (e.x, e.y)
        self.pan = e.button == 2 or (not self.tool and not self.compare)
        if not self.pan:
            if self.tool:
                u, v = self.uv(e)
                if 0 <= u <= 1 and 0 <= v <= 1:
                    self.points = [(u, v)]
            else:
                self.split = np.clip(self.uv(e)[0], 0, 1)
        self.queue_draw()

    def move(self, widget, e):
        self.loc = (e.x, e.y)
        if self.down:
            if self.pan:
                self.offset += np.array(self.loc) - self.down
                self.down = self.loc
            elif self.points:
                u, v = self.uv(e)
                self.points.append((float(np.clip(u, 0, 1)), float(np.clip(v, 0, 1))))
            elif self.compare:
                self.split = np.clip(self.uv(e)[0], 0, 1)
        self.queue_draw()

    def release(self, widget, e):
        if self.points:
            self.callback(self.tool, self.radius, self.points)
        self.points = []
        self.down = None
        self.queue_draw()
