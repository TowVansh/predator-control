#!/usr/bin/python3
"""Predator Control window. Shows the service's status and saves your choices; closing it changes nothing."""
import json, os, time
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk

SETTINGS = "/var/lib/predator-control/settings.json"
STATUS = "/run/predator-control/status.json"
CSS = """
window { background: #16161a; color: white; }
.big { font-size: 34px; font-weight: 800; }
.head { font-size: 12px; font-weight: 700; color: #a0a0ac; }
.cpu { color: #00c8a0; } .gpu { color: #8aa4ff; } .hot { color: #ff6e50; }
.info { color: #b4b4c0; }
togglebutton, button.pick { background: #26262d; color: white; border-radius: 8px; padding: 8px 4px; }
button:checked { background: #00c8a0; color: #08110f; }
"""


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class Chart(Gtk.Widget):
    """Last 5 minutes, 30 to 100 °C."""
    hist = []

    def add(self, *point):
        if not self.hist or self.hist[-1][0] != point[0]:
            self.hist = (self.hist + [point])[-150:]
            self.queue_draw()

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        snap.append_color(rgb("#1f1f24"), Graphene.Rect().init(0, 0, w, h))
        for i, color in ((1, "#00c8a0"), (2, "#8aa4ff")):
            path = Gsk.PathBuilder()
            for n, p in enumerate(self.hist):
                x = w - (len(self.hist) - 1 - n) * w / 149
                y = h - 3 - (min(max(p[i], 30), 100) - 30) / 70 * (h - 6)
                (path.line_to if n else path.move_to)(x, y)
            snap.append_stroke(path.to_path(), Gsk.Stroke.new(2), rgb(color))


def rgb(text):
    c = Gdk.RGBA()
    c.parse(text)
    return c


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="local.predator.Control")
        self.cfg, self.win = load(SETTINGS), None

    def do_activate(self):
        if self.win:
            return self.win.present()
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 600)
        box = Gtk.Box(orientation=1, spacing=8, margin_start=20, margin_end=20, margin_bottom=20)

        stats = Gtk.Box(homogeneous=True)
        self.lab = {}
        for k in ("cpu", "gpu"):
            col = Gtk.Box(orientation=1)
            col.append(self.label(k.upper(), "head", k))
            self.lab[k] = self.label("--", "big")
            self.lab[k + "i"] = self.label("", "info")
            col.append(self.lab[k])
            col.append(self.lab[k + "i"])
            stats.append(col)
        box.append(stats)
        self.chart = Chart(height_request=80, margin_top=6)
        box.append(self.chart)
        self.why = self.label("", "info")
        self.why.set_wrap(True)
        box.append(self.why)

        box.append(self.label("MODE", "head"))
        box.append(self.row("mode", "smart", [("Smart", "smart"), ("Quiet", "quiet"), ("Balanced", "balanced"),
                                              ("Perf", "performance"), ("Turbo", "turbo")]))
        self.fan_head = self.label("FANS", "head")
        box.append(self.fan_head)
        self.fans = self.row("fan", "curve", [("Auto", "auto"), ("Curve", "curve"), ("Max", "max")])
        box.append(self.fans)
        box.append(self.label("KEYBOARD LIGHTS", "head"))
        box.append(self.row("effect", "static", [(e.title(), e) for e in
                                                 ("off", "static", "breathing", "wave", "rainbow")]))
        lights = Gtk.Box(spacing=12)
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue = (c / 255 for c in self.cfg.get("color", [63, 46, 82]))
        rgba.alpha = 1
        color = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), rgba=rgba,
                                      tooltip_text="Keyboard color")
        color.connect("notify::rgba", lambda b, _: self.save("color", [
            round(c * 255) for c in (b.get_rgba().red, b.get_rgba().green, b.get_rgba().blue)]))
        scale = Gtk.Scale.new_with_range(0, 0, 100, 5)
        scale.set_hexpand(True)
        scale.set_tooltip_text("Keyboard brightness")
        scale.set_value(self.cfg.get("brightness", 100))
        scale.connect("value-changed", lambda s: self.save("brightness", int(s.get_value())))
        lights.append(color)
        lights.append(scale)
        box.append(lights)

        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        self.win = Adw.ApplicationWindow(application=self, title="Predator Control", content=view,
                                         default_width=460, resizable=False)
        self.refresh()
        GLib.timeout_add_seconds(2, self.refresh)
        self.win.present()

    @staticmethod
    def label(text, *classes):
        return Gtk.Label(label=text, xalign=0, css_classes=list(classes))

    def row(self, key, default, options):
        box, first = Gtk.Box(spacing=6, homogeneous=True), None
        for text, value in options:
            b = Gtk.ToggleButton(label=text, active=self.cfg.get(key, default) == value)
            b.set_group(first) if first else None
            first = first or b
            b.connect("toggled", lambda b, v=value: b.get_active() and self.save(key, v))
            box.append(b)
        return box

    def save(self, key, value):
        self.cfg[key] = value
        try:
            with open(SETTINGS + ".tmp", "w") as f:
                json.dump(self.cfg, f, indent=1)
            os.replace(SETTINGS + ".tmp", SETTINGS)
        except OSError as e:
            self.why.set_label(f"Could not save: {e.strerror}")
        GLib.timeout_add(900, lambda: self.refresh() and False)

    def refresh(self):
        s = load(STATUS)
        smart = self.cfg.get("mode", "smart") == "smart"
        self.fans.set_sensitive(not smart and s.get("fan_ok", True))
        self.fan_head.set_label("FANS (Smart runs them)" if smart else "FANS")
        if time.time() - s.get("time", 0) > 10:
            self.why.set_label("The background service isn't running.")
            return True
        for k, fan, limit in (("cpu", "fan1", 85), ("gpu", "fan2", 80)):
            self.lab[k].set_label(f"{s[k + '_t']}°C")
            (self.lab[k].add_css_class if s[k + "_t"] >= limit else self.lab[k].remove_css_class)("hot")
            self.lab[k + "i"].set_label(f"{s[k + '_l']}% load · fan {s[fan]} rpm")
        text = f"{s['power'].title()} · boost {'on' if s['boost'] else 'off'} · {s['why']}"
        self.why.set_label(text if s["fan_ok"] else text + " · fan control unavailable")
        self.chart.add(s["time"], s["cpu_t"], s["gpu_t"])
        return True


App().run()
