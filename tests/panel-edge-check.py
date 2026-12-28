"""One case of panel-edge-check.sh; runs inside its private D-Bus session."""

import os
import subprocess
import sys
import time

import numpy as np
from PIL import Image

# Visible difference (of 255) allowed where the changed area ends. A shadow that
# fades out stays far below this, a cut-off one or a blur region does not.
MAX_EDGE = 5
PANEL = np.array([0x1B, 0x1C, 0x20])

BACKGROUND = """
import sys, gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gdk
def activate(app):
    css = Gtk.CssProvider()
    css.load_from_string('window { background: %s; }' % sys.argv[1])
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 900)
    window = Gtk.ApplicationWindow(application=app, decorated=False)
    window.fullscreen()
    window.present()
app = Gtk.Application(application_id='test.background')
app.connect('activate', activate)
app.run([])
"""
# Fine stripes make a blur visible. Grey instead of black: a shadow does not
# change black, which would hide where it ends.
STRIPES = "repeating-linear-gradient(90deg, #fff 0 4px, #999 4px 8px)"


def wait_for(what, check, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        result = check()
        if result is not None:
            return result
        time.sleep(0.2)
    print(f"FAIL {what} did not appear")
    raise SystemExit(2)


def main():
    binary, directory, background, scale, query = sys.argv[1:]
    scale = float(scale)
    log = open(f"{directory}/session.log", "w")
    children = []

    def start(*command, **env):
        child = subprocess.Popen(
            command, stdout=log, stderr=log, env={**os.environ, **env}
        )
        children.append(child)
        return child

    def shoot(name):
        path = f"{directory}/{name}.png"
        if os.path.exists(path):
            os.remove(path)
        subprocess.run(
            ["spectacle", "-b", "-n", "-f", "-o", path],
            stdout=log, stderr=log, timeout=15,
        )
        if not os.path.exists(path):
            return None
        return np.asarray(Image.open(path).convert("RGB")).astype(int)

    try:
        socket = "nursearch-edge"
        size = [str(int(side * scale)) for side in (1280, 800)]
        start("kwin_wayland", "--virtual", "--no-lockscreen", "--socket", socket,
              "--width", size[0], "--height", size[1])
        path = f"{os.environ['XDG_RUNTIME_DIR']}/{socket}"
        wait_for("KWin", lambda: os.path.exists(path) or None)
        os.environ["WAYLAND_DISPLAY"] = socket
        os.environ["QT_QPA_PLATFORM"] = "wayland"
        if scale != 1:
            subprocess.run(["kscreen-doctor", f"output.Virtual-0.scale.{scale}"],
                           stdout=log, stderr=log, timeout=15)

        stripes = background == "stripes"
        start(sys.executable, "-c", BACKGROUND, STRIPES if stripes else background)

        def background_ready():
            image = shoot("before")
            if image is None:
                return None
            centre = image[image.shape[0] // 2]
            if stripes:
                ready = abs(centre.min() - 0x99) <= 2 and centre.max() > 245
            else:
                color = [int(background[i:i + 2], 16) for i in (1, 3, 5)]
                ready = np.abs(centre - color).max() <= 2
            return image if ready else None

        before = wait_for("background", background_ready)
        start(binary, NURSEARCH_DEBUG_QUERY=query)

        def panel_ready():
            image = shoot("after")
            if image is None or image.shape != before.shape:
                return None
            share = (np.abs(image - PANEL).max(2) <= 2).mean()
            return image if share > 0.05 else None

        wait_for("panel", panel_ready)
        time.sleep(0.8)  # Let results and KWin's window animation settle.
        after = shoot("after")

        changed = np.abs(after - before).max(2)
        rows = np.where((changed > 1).any(1))[0]
        columns = np.where((changed > 1).any(0))[0]
        top, bottom, left, right = rows[0], rows[-1], columns[0], columns[-1]
        edges = {
            "top": changed[top, left:right + 1].max(),
            "bottom": changed[bottom, left:right + 1].max(),
            "left": changed[top:bottom + 1, left].max(),
            "right": changed[top:bottom + 1, right].max(),
        }
        bad = max(edges.values()) > MAX_EDGE
        detail = " ".join(f"{side}={value}" for side, value in edges.items())
        area = f"{(right - left + 1) / scale:.0f}x{(bottom - top + 1) / scale:.0f}"
        print(f"{'FAIL box behind the panel' if bad else 'ok'}: "
              f"step where the changed area ends: {detail} (max {MAX_EDGE}), area {area}")
        raise SystemExit(1 if bad else 0)
    finally:
        for child in reversed(children):
            child.terminate()
        for child in children:
            try:
                child.wait(3)
            except subprocess.TimeoutExpired:
                child.kill()


main()
