#!/usr/bin/python3 -I
# SPDX-License-Identifier: MIT
"""Optional GTK 3 interface. Only the CLI decides if a repair is permitted."""
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango
except (ImportError, ValueError):
    sys.exit("Install python3-gi and gir1.2-gtk-3.0, or run ./uncappop check.")


ROOT = Path(__file__).resolve().parent
CLI = ROOT / "uncappop"
ICON = ROOT / "assets/uncappop.svg"
CSS = b"""
.uncap, .uncap viewport { background: #101922; color: #edf5f6; }
.uncap label { color: #edf5f6; }
.uncap .brand { font-size: 17px; font-weight: 800; }
.uncap .model { font-size: 15px; font-weight: 600; }
.uncap .caption { color: #a9bbc9; font-size: 13px; }
.uncap .panel { background: #172632; border: 1px solid #2b404e; border-radius: 14px; }
.uncap .headline { font-size: 21px; font-weight: 700; color: #71e3d7; }
.uncap .caution { color: #ffcf70; }
.uncap .number { font-size: 22px; font-weight: bold; }
.uncap .limit-match { color: #55e888; }
.uncap .limit-mismatch { color: #ffdb4d; }
.uncap .datum { font-size: 15px; font-weight: 600; }
.uncap separator { background: #314652; min-height: 1px; }
.uncap button { background: #223846; border: 1px solid #3b5260; border-radius: 8px;
    box-shadow: none; text-shadow: none; padding: 9px 16px; }
.uncap button:hover { background: #304956; }
.uncap button:focus { outline: 2px solid #71e3d7; outline-offset: 2px; }
.uncap button:disabled { opacity: 0.55; }
.uncap button.repair { background: #ffcf70; border-color: #ffcf70; }
.uncap button.repair:hover { background: #ffdd94; }
.uncap button.repair label { color: #182328; font-weight: bold; }
.uncap button.repair:disabled { background: #314652; border-color: #3b5260; }
.uncap button.repair:disabled label { color: #b7c9d5; }
"""


def install_style():
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


def label(text, style, align=0):
    widget = Gtk.Label(label=text, xalign=align)
    widget.set_line_wrap(True)
    widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    widget.set_max_width_chars(54)
    widget.get_style_context().add_class(style)
    return widget


def ghz(khz):
    return f"{khz / 1_000_000:.2f} GHz" if isinstance(khz, int) and khz > 0 else "—"


def request(repair=False):
    args = ["repair", "--yes", "--json"] if repair else ["check", "--json"]
    try:
        # The CLI bounds each D-Bus call. Do not interrupt a profile transition.
        result = subprocess.run(
            [str(CLI), *args], stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", check=False,
        )
        report = json.loads(result.stdout)
        if not isinstance(report, dict) or "state" not in report:
            raise ValueError("Unexpected CLI output")
        return report  # Refusals and partial failures also produce valid JSON.
    except (OSError, ValueError):
        return {
            "state": "unknown", "action": "failed",
            "message": "Could not read the CPU check result.",
            "detail": ("Check your power profile in Settings before retrying."
                       if repair else "Run ./uncappop check in a terminal for details."),
        }


class Window(Gtk.Window):
    __gtype_name__ = "UncapPOPWindow"

    def __init__(self, autocheck=True):
        super().__init__(title="UncapPOP!")
        self.set_default_size(610, 565)
        self.busy = self.repairing = self.closed = self.eligible = False
        self.connect("delete-event", lambda *_: self.repairing)
        self.connect("destroy", self._destroy)
        self.connect("key-press-event", self._key)

        scroll = Gtk.ScrolledWindow()
        scroll.get_style_context().add_class("uncap")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add(scroll)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        body.set_border_width(24)
        scroll.add(body)
        top = Gtk.Box(spacing=10)
        try:
            icon = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ICON), 38, 38, True)
            self.set_icon(icon)
            top.pack_start(Gtk.Image.new_from_pixbuf(icon), False, False, 0)
        except GLib.Error:
            pass
        top.pack_start(label("UncapPOP!", "brand"), False, False, 0)
        self.spinner = Gtk.Spinner()
        top.pack_end(self.spinner, False, False, 0)
        self.os_name = label("", "caption", 1)
        top.pack_end(self.os_name, False, False, 0)
        body.pack_start(top, False, False, 0)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("panel")
        card.pack_start(panel, True, True, 0)
        panel.set_border_width(20)
        self.headline = label("Checking CPU limits…", "headline")
        self.message = label("", "body")
        self.detail = label("", "caption")
        for line in (self.headline, self.message, self.detail):
            panel.pack_start(line, False, False, 0)
        panel.pack_start(Gtk.Separator(), False, False, 5)
        self.frequencies = self._row(panel, ("Current limit", "Base clock", "CPU maximum"), "number")
        self.boost_note = label("", "caption")
        panel.pack_start(self.boost_note, False, False, 0)
        body.pack_start(card, False, False, 2)
        self.cpu = label("", "model")
        body.pack_start(self.cpu, False, False, 0)
        self.conditions = self._row(body, ("Profile", "Power source", "CPU temperature"), "datum")

        buttons = Gtk.Box(spacing=10)
        self.refresh = Gtk.Button.new_with_mnemonic("_Refresh")
        self.refresh.set_tooltip_text("Check again (Ctrl+R)")
        self.refresh.connect("clicked", lambda *_: self.start())
        self.repair = Gtk.Button.new_with_mnemonic("_Uncap Full Power")
        self.repair.set_tooltip_text("Review and confirm a one-time power profile refresh.")
        self.repair.get_style_context().add_class("repair")
        self.repair.set_sensitive(False)
        self.repair.connect("clicked", self._confirm)
        buttons.pack_start(self.refresh, False, False, 0)
        buttons.pack_end(self.repair, False, False, 0)
        body.pack_end(buttons, False, False, 2)
        if autocheck:
            self.start()

    @staticmethod
    def _row(box, titles, style):
        row = Gtk.Box(spacing=8, homogeneous=True)
        values = []
        for title in titles:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col.pack_start(label(title, "caption"), False, False, 0)
            values.append(label("—", style))
            col.pack_start(values[-1], False, False, 0)
            row.pack_start(col, True, True, 0)
        box.pack_start(row, False, False, 3)
        return values

    def _destroy(self, *_):
        self.closed = True
        if Gtk.main_level():
            Gtk.main_quit()

    def _key(self, _, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if event.keyval == Gdk.KEY_r and self.refresh.is_sensitive():
                self.start()
                return True
            if event.keyval == Gdk.KEY_q and not self.repairing:
                self.close()
                return True
        return False

    def render(self, report):
        state, action = report.get("state"), report.get("action")
        title = {"ok": "No profile cap detected", "candidate": "Possible leftover limit",
                 "blocked": "Repair unavailable"}.get(state, "Check inconclusive")
        title = {"failed": "Could not verify the result", "refused": "Repair skipped",
                 "restored": "CPU limit restored", "unchanged": "Limit unchanged"}.get(action, title)
        self.headline.set_text(title)
        style = self.headline.get_style_context()
        caution = state != "ok" or action in ("failed", "refused", "unchanged")
        (style.add_class if caution else style.remove_class)("caution")
        message = "" if state == "ok" else (report.get("message") or "")
        self.message.set_text(message)
        self.message.set_no_show_all(not message)
        self.message.set_visible(bool(message))
        detail = report.get("detail") or ""
        self.detail.set_text(detail)
        self.detail.set_no_show_all(not detail)
        self.detail.set_visible(bool(detail))
        self.os_name.set_text(report.get("os") or "System unknown")
        self.cpu.set_text(report.get("cpu") or "CPU unknown")
        for value, key in zip(self.frequencies, ("limit_khz", "base_khz", "max_khz")):
            value.set_text(ghz(report.get(key)))
        # Compare raw kHz so rounding to two decimal places cannot hide a cap.
        limit, maximum = report.get("limit_khz"), report.get("max_khz")
        current = self.frequencies[0]
        color = current.get_style_context()
        for name in ("limit-match", "limit-mismatch"):
            color.remove_class(name)
        if all(type(v) is int and v > 0 for v in (limit, maximum)):
            matches = limit == maximum
            color.add_class("limit-match" if matches else "limit-mismatch")
            hint = ("Current limit matches the CPU maximum." if matches else
                    f"Current limit {limit:,} kHz differs from the maximum of {maximum:,} kHz.")
        else:
            hint = "A single limit or maximum is unavailable."
        current.set_tooltip_text(hint)
        current.get_accessible().set_description(hint)
        boost = ""
        if state == "ok" and color.has_class("limit-match"):
            boost = ('Your CPU can boost up to its allowed limit.\u00a0'
                     '<span foreground="#55e888" weight="bold" size="large">✓</span>')
        self.boost_note.set_markup(boost)
        self.boost_note.set_no_show_all(not boost)
        self.boost_note.set_visible(bool(boost))
        ac, temp = report.get("ac"), report.get("temperature_c")
        self.conditions[0].set_text(report.get("profile") or "Unknown")
        self.conditions[1].set_text({True: "AC power", False: "Battery"}.get(ac, "Unknown"))
        self.conditions[2].set_text(f"{temp:.0f} °C" if isinstance(temp, (int, float)) else "Unknown")
        self.eligible = state == "candidate" and action == "checked"
        self.repair.set_sensitive(self.eligible and not self.busy)

    def _confirm(self, _):
        if self.busy or not self.eligible:
            return
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, destroy_with_parent=True,
            message_type=Gtk.MessageType.WARNING, text="Reapply the Performance profile?",
        )
        dialog.format_secondary_text(
            "Save your work and stay connected to AC power. If you set this CPU limit "
            "intentionally, choose Cancel.\n\nUncapPOP! will recheck the system, switch "
            "to Balanced, then request Performance. Brightness may change. If interrupted, "
            "the computer may stay in Balanced."
        )
        dialog.add_button("_Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("_Reapply once", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        answer = dialog.run()
        dialog.destroy()
        if answer == Gtk.ResponseType.ACCEPT and not self.closed:
            self.start(repair=True)

    def start(self, repair=False):
        if self.closed or self.busy or (repair and not self.eligible):
            return
        self.busy, self.repairing, self.eligible = True, repair, False
        self.refresh.set_sensitive(False)
        self.repair.set_sensitive(False)
        self.spinner.start()
        self.boost_note.set_text("")
        self.boost_note.set_no_show_all(True)
        self.boost_note.hide()
        self.headline.set_text("Rechecking and applying…" if repair else "Checking CPU limits…")
        self.message.set_text("Keep AC power connected." if repair else "Reading power and frequency settings.")
        self.message.set_no_show_all(False)
        self.message.show()
        self.detail.set_no_show_all(True)
        self.detail.hide()

        def worker():
            GLib.idle_add(self._complete, request(repair))

        Thread(target=worker, daemon=not repair).start()

    def _complete(self, report):
        if not self.closed:
            self.busy = self.repairing = False
            self.spinner.stop()
            self.render(report)
            self.refresh.set_sensitive(True)
        return False


def main():
    if not Gtk.init_check()[0]:
        sys.exit("A graphical session is required. Use ./uncappop check in a terminal.")
    install_style()
    window = Window()
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
