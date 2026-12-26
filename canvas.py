"""Interactive GTK 3 viewport. Brush and jaw coordinates use the unframed image."""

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
        self.jaws = {}
        self.jaw_drag = None
        self.jaw_moving = False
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

    def set_jaws(self, lines, callback):
        """Replace normalized per-face polylines, keeping the grabbed knot during redraw."""
        if self.jaw_drag and self.jaw_drag[0] not in lines:
            self.jaw_drag = self.down = None
            self.jaw_moving = False
        self.jaws, self.jaw_callback = lines, callback
        self.queue_draw()

    def focus_jaws(self):
        """Fit selected contours with enough space to see the neck."""
        if not self.jaws:
            return
        points = np.vstack(list(self.jaws.values()))
        low, high = points.min(axis=0), points.max(axis=0)
        width, height = self.get_allocated_width(), self.get_allocated_height()
        self.fit()
        _, _, w, h = self.area(self.photo)
        extent = (high - low) * (w, h)
        self.magnify(min(width * 0.74 / max(1, extent[0]), height * 0.52 / max(1, extent[1])))
        _, _, w, h = self.area(self.photo)
        self.offset[:] = (0.5 - (low + high) / 2) * [w, h]
        self.offset[1] -= height * 0.05
        self.limit_pan()
        self.queue_draw()

    def limit_pan(self):
        x, y, w, h = self.area(self.photo)
        self.offset[:] = (
            x + (w - self.get_allocated_width()) / 2,
            y + (h - self.get_allocated_height()) / 2,
        )

    def jaw_hit(self, loc):
        if not self.jaws or self.original or self.tool or loc is None:
            return None
        x, y, w, h = self.area(self.photo)
        # Pick the closest knot within a constant screen-space radius, even
        # when several people or a small face make the handles close together.
        best, hit = 10**2, None
        for key, line in self.jaws.items():
            for i, (u, v) in enumerate(line):
                distance = (x + u * w - loc[0]) ** 2 + (y + v * h - loc[1]) ** 2
                if distance < best:
                    best, hit = distance, (key, i)
        return hit

    def draw_jaws(self, c, x, y, w, h):
        hot = self.jaw_drag or self.jaw_hit(self.loc)
        c.save()
        for key, line in self.jaws.items():
            points = [(x + u * w, y + v * h) for u, v in line]
            c.new_path()
            for px, py in points:
                c.line_to(px, py)
            c.set_source_rgba(0.02, 0.07, 0.10, 0.66)
            c.set_line_width(3.2)
            c.stroke_preserve()
            c.set_source_rgba(0.43, 1, 0.89, 0.95)
            c.set_line_width(1.4)
            c.stroke()
            for i, (px, py) in enumerate(points):
                active, center = hot == (key, i), i == len(points) // 2
                radius = 6 if active else 4.5 if center else 3.5
                c.arc(px, py, radius, 0, 6.284)
                c.set_source_rgba(0.02, 0.06, 0.09, 0.8)
                c.set_line_width(3)
                c.stroke_preserve()
                color = (1, 0.72, 0.30) if center or active else (0.32, 0.95, 0.84)
                c.set_source_rgb(*color)
                c.fill_preserve()
                c.set_source_rgb(1, 1, 1)
                c.set_line_width(1.2)
                c.stroke()
        c.restore()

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
        if self.jaws and not self.original and not self.tool:
            self.draw_jaws(c, x, y, w, h)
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
        if e.button == 1:
            hit = self.jaw_hit((e.x, e.y))
            if hit:
                key, i = hit
                u, v = self.jaws[key][i]
                if getattr(e, "type", None) == Gdk.EventType.DOUBLE_BUTTON_PRESS:
                    self.jaw_drag = self.down = None
                    self.jaw_callback("reset", key, i, u, v)
                else:
                    self.down = self.loc = (e.x, e.y)
                    self.jaw_drag, self.jaw_moving = hit, False
                    self.jaw_start = (u, v)
                self.queue_draw()
                return True
        if self.jaw_drag:
            return True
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
        if self.jaw_drag:
            if self.original or self.tool or (self.loc == self.down and not self.jaw_moving):
                return True
            # Begin on actual movement so a click or double-click cannot
            # add a spurious undo step. Keep the initial pointer offset.
            if not self.jaw_moving:
                self.jaw_moving = True
                self.jaw_callback("begin", *self.jaw_drag, *self.jaw_start)
            _, _, w, h = self.area(self.photo)
            u = self.jaw_start[0] + (e.x - self.down[0]) / w
            v = self.jaw_start[1] + (e.y - self.down[1]) / h
            self.jaw_callback("move", *self.jaw_drag, float(u), float(v))
        elif self.down:
            if self.pan:
                self.offset += np.array(self.loc) - self.down
                self.limit_pan()
                self.down = self.loc
            elif self.points:
                u, v = self.uv(e)
                self.points.append((float(np.clip(u, 0, 1)), float(np.clip(v, 0, 1))))
            elif self.compare:
                self.split = np.clip(self.uv(e)[0], 0, 1)
        self.queue_draw()

    def release(self, widget, e):
        if self.jaw_drag:
            if e.button != 1:
                return True
            if (e.x, e.y) != self.loc:
                self.move(widget, e)
            if self.jaw_drag and self.jaw_moving:
                key, i = self.jaw_drag
                self.jaw_callback("end", key, i, *self.jaws[key][i])
            self.jaw_drag = None
            self.jaw_moving = False
        if self.points:
            self.callback(self.tool, self.radius, self.points)
        self.points = []
        self.down = None
        self.queue_draw()
