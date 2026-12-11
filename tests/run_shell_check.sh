#!/usr/bin/env bash
# Loads the extension in a fully isolated headless GNOME Shell (its own HOME, data,
# configuration, runtime and D-Bus) and asks it for a capture over D-Bus.
# Mouse selection is replaced by a fixed rectangle and gnome-ai-lens by a log of its
# arguments. Needs gnome-shell.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")/.."
UUID=gnome-ai-lens@arocca.local

if [[ -z "${GNOME_AI_LENS_IN_BUS:-}" ]]; then
  command -v gnome-shell >/dev/null || { echo "gnome-shell is required." >&2; exit 1; }
  root=$(mktemp -d /tmp/clsh.XXXX)   # short: Wayland socket paths are limited to 108 bytes
  # shellcheck disable=SC2329  # invoked from the trap
  cleanup() {
    # The document portal and gvfs mount FUSE in the isolated runtime: unmount before deleting.
    for mount in "$root/run/doc" "$root/run/gvfs"; do
      fusermount3 -uz "$mount" 2>/dev/null || true
    done
    rm -rf "$root" 2>/dev/null || { sleep 1; rm -rf "$root"; }
  }
  trap cleanup EXIT
  mkdir -p "$root"/{home/.local/bin,data/applications,config/glib-2.0/settings,run}
  chmod 700 "$root/run"
  make -s install PREFIX="$root/data/prefix" EXTENSIONDIR="$root/data/gnome-shell/extensions" \
       AUTOSTARTDIR="$root/autostart" >/dev/null
  ext="$root/data/gnome-shell/extensions/$UUID"
  sed -i 's|const rect = await new SelectArea().selectAsync();|const rect = {x: 100, y: 100, width: 400, height: 300};|' \
      "$ext/capture.js"
  # Report where the immersive view ends up (after any later move by the window manager).
  # shellcheck disable=SC2016  # JavaScript template, not shell
  sed -i 's|^        win.make_above();|&\n    const report = () => { const r = win.get_frame_rect(); console.log(`immersive at ${r.x} ${r.y} ${r.width} ${r.height}`); };\n    report();\n    win.connect("position-changed", report);\n    win.connect("size-changed", report);|' \
      "$ext/immersive.js"
  sed "s|@BINDIR@|$root/home/.local/bin|" data/local.arocca.GnomeAILens.desktop.in \
      > "$root/data/applications/local.arocca.GnomeAILens.desktop"
  # shellcheck disable=SC2016  # variables expand in the generated script
  printf '#!/bin/sh\necho "$* | token=${XDG_ACTIVATION_TOKEN:+yes}" >> %s/calls.log\n' "$root" \
      > "$root/home/.local/bin/gnome-ai-lens"
  chmod +x "$root/home/.local/bin/gnome-ai-lens"
  printf "[org/gnome/shell]\nenabled-extensions=['%s']\ndisable-user-extensions=false\n" "$UUID" \
      > "$root/config/glib-2.0/settings/keyfile"
  status=0
  HOME="$root/home" XDG_DATA_HOME="$root/data" XDG_CONFIG_HOME="$root/config" \
    XDG_RUNTIME_DIR="$root/run" GSETTINGS_BACKEND=keyfile GNOME_AI_LENS_IN_BUS="$root" \
    dbus-run-session -- "$0" 2>/dev/null || status=$?
  exit "$status"
fi

root=$GNOME_AI_LENS_IN_BUS
gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800 > "$root/shell.log" 2>&1 &
shell_pid=$!
trap 'kill $shell_pid 2>/dev/null || true' EXIT

fail() { echo "  ✗ $*"; status=1; }
pass() { echo "  ✓ $*"; }
status=0
for _ in $(seq 60); do
  gdbus introspect --session --dest local.arocca.GnomeAILensShell \
    --object-path /local/arocca/GnomeAILensShell >/dev/null 2>&1 && break
  sleep 0.5
done

echo "Extension on GNOME Shell $(gnome-shell --version | grep -o '[0-9.]\+')"
if gdbus call --session --dest local.arocca.GnomeAILensShell --object-path /local/arocca/GnomeAILensShell \
     --method local.arocca.GnomeAILensShell.Capture >/dev/null 2>&1; then
  pass "exports Capture() over D-Bus"
else
  fail "does not export Capture() over D-Bus"
fi
for _ in $(seq 20); do [[ -s "$root/calls.log" ]] && break; sleep 0.25; done

call=$(cat "$root/calls.log" 2>/dev/null || true)
png=$(grep -o '/[^ ]*\.png' <<< "$call" || true)
if [[ -n $png ]]; then pass "launched gnome-ai-lens with the capture"; else fail "did not launch gnome-ai-lens ($call)"; fi
if [[ -n $png ]] && python3 -c "
import sys, gi; gi.require_version('GdkPixbuf', '2.0'); from gi.repository import GdkPixbuf
p = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); sys.exit((p.get_width(), p.get_height()) != (400, 300))" "$png"; then
  pass "the capture is the selected area (400×300)"
else
  fail "the capture does not match the selected area"
fi
if [[ $call == *"token=yes"* ]]; then
  pass "with an activation token (the window can take focus)"
else
  fail "without an activation token"
fi
# Open windows: listed and captured only while the chat (a window with the app's id) has focus.
export WAYLAND_DISPLAY=wayland-0 GDK_BACKEND=wayland GTK_A11Y=none
python3 tests/window_client.py org.example.Target "Lens target" 320 200 >/dev/null 2>&1 &
sleep 2
windows_call() {
  python3 - "$@" <<'PY'
import sys
from gi.repository import Gio, GLib
method, *args = sys.argv[1:]
params = {'CaptureWindow': lambda: GLib.Variant('(t)', (int(args[0]),))}.get(method, lambda: None)()
try:
    result = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
        'local.arocca.GnomeAILensShell', '/local/arocca/GnomeAILensShell',
        'local.arocca.GnomeAILensShell', method, params, None, Gio.DBusCallFlags.NONE, 5000).unpack()
except GLib.Error as error:
    print('ERROR', Gio.DBusError.strip_remote_error(error) or error.message)
    sys.exit()
if method == 'ListWindows':
    for wid, app, title, app_id in result[0]:
        print(wid, title, sep='\t')
else:
    print(*result, sep='\t')
PY
}
listed=$(windows_call ListWindows)
if [[ $listed == ERROR* ]]; then
  pass "refuses to list windows when the chat does not have focus"
else
  fail "listed windows without the chat having focus: $listed"
fi
python3 tests/window_client.py local.arocca.GnomeAILens "GNOME AI Lens" 400 300 >/dev/null 2>&1 &
sleep 2
listed=$(windows_call ListWindows)
target=$(awk -F '\t' '$2 == "Lens target" {print $1}' <<< "$listed")
if [[ -n $target && $listed != *"GNOME AI Lens"* ]]; then
  pass "lists the open windows, without the chat itself"
else
  fail "unexpected window list: $listed"
fi
shot=$(windows_call CaptureWindow "${target:-0}")
if [[ $shot == ERROR* || -z $shot ]]; then
  fail "CaptureWindow failed: $shot"
else
  size=$(python3 -c "
import sys, gi; gi.require_version('GdkPixbuf', '2.0'); from gi.repository import GdkPixbuf
p = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); print(p.get_width(), p.get_height())" "${shot%%$'\t'*}")
  if [[ $size == "320 200" && $shot == *"Lens target"* ]]; then
    pass "captures a covered window, cropped to its frame (320×200), with its source"
  else
    fail "CaptureWindow returned $shot ($size)"
  fi
fi
screen=$(windows_call CaptureScreen)
if [[ -f $screen ]] && python3 -c "
import sys, gi; gi.require_version('GdkPixbuf', '2.0'); from gi.repository import GdkPixbuf
p = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); sys.exit((p.get_width(), p.get_height()) != (1280, 800))" "$screen"; then
  pass "captures the whole screen (1280×800)"
else
  fail "CaptureScreen returned $screen"
fi

# The immersive view (a window with the app's id and that title) goes against the right
# edge, under the top bar, at the full height of the screen.
python3 tests/window_client.py local.arocca.GnomeAILens "GNOME AI Lens · Vista inmersiva" 640 150 \
    >/dev/null 2>&1 &
immersive=$!
sleep 2
place=$(grep -o 'immersive at [0-9]* [0-9]* [0-9]* [0-9]*' "$root/shell.log" | tail -1 || true)
read -r _ _ x y w h <<< "${place:-immersive at}" || true
if [[ -n $place ]] && (( x + w == 1280 && y > 0 && y < 60 && y + h == 800 )); then
  pass "docks the immersive view to the right edge, at full height (${w}×${h} at $x,$y)"
else
  fail "the immersive view is not docked: ${place:-not placed}"
fi

# Input as a remote desktop session sends it (Mutter's RemoteDesktop): `escape`, or
# `click X Y` (the pointer goes there from the bottom-left corner, which has no hot
# corner by default).
remote_input() {
  python3 - "$@" <<'PY'
import sys, time
from gi.repository import Gio, GLib
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
def call(path, iface, method, params=None):
    return bus.call_sync('org.gnome.Mutter.RemoteDesktop', path, iface, method, params, None,
                         Gio.DBusCallFlags.NONE, 5000).unpack()
session, = call('/org/gnome/Mutter/RemoteDesktop', 'org.gnome.Mutter.RemoteDesktop', 'CreateSession')
iface = 'org.gnome.Mutter.RemoteDesktop.Session'
call(session, iface, 'Start')
if sys.argv[1] == 'escape':
    for pressed in (True, False):
        call(session, iface, 'NotifyKeyboardKeysym', GLib.Variant('(ub)', (0xff1b, pressed)))
else:
    x, y = float(sys.argv[2]), float(sys.argv[3])
    for _ in range(4):  # off the top-left hot corner first, should it be there
        call(session, iface, 'NotifyPointerMotionRelative', GLib.Variant('(dd)', (60, 60)))
    for _ in range(30):
        call(session, iface, 'NotifyPointerMotionRelative', GLib.Variant('(dd)', (-100, 100)))
    time.sleep(0.2)
    for _ in range(20):
        call(session, iface, 'NotifyPointerMotionRelative', GLib.Variant('(dd)', (x / 20, (y - 799) / 20)))
        time.sleep(0.01)
    time.sleep(0.2)
    for pressed in (True, False):
        call(session, iface, 'NotifyPointerButton', GLib.Variant('(ib)', (272, pressed)))  # BTN_LEFT
        time.sleep(0.05)
time.sleep(0.3)
call(session, iface, 'Stop')
PY
}
# A press outside the view closes it, one on it does not (the overview, which takes
# presses for itself, goes first).
remote_input escape 2>"$root/input.err" || fail "could not send input: $(tail -1 "$root/input.err")"
sleep 0.5
remote_input click 1000 400
sleep 0.5
if kill -0 "$immersive" 2>/dev/null; then
  pass "a press on the immersive view leaves it open"
else
  fail "a press on the immersive view closed it"
fi
remote_input click 100 400
for _ in $(seq 8); do kill -0 "$immersive" 2>/dev/null || break; sleep 0.25; done
if kill -0 "$immersive" 2>/dev/null; then
  fail "a press outside the immersive view did not close it"
else
  pass "a press outside the immersive view closes it"
fi
# On another window (a maximized one, under the view): it takes the focus, and the
# view closes.
python3 tests/window_client.py local.arocca.Other "Other window" 300 300 maximized \
    >/dev/null 2>&1 &
other=$!
sleep 1
python3 tests/window_client.py local.arocca.GnomeAILens "GNOME AI Lens · Vista inmersiva" 640 150 \
    >/dev/null 2>&1 &
immersive=$!
sleep 2
remote_input click 1000 400  # the view takes the focus
sleep 0.5
if kill -0 "$immersive" 2>/dev/null; then
  remote_input click 100 400
  for _ in $(seq 8); do kill -0 "$immersive" 2>/dev/null || break; sleep 0.25; done
  if kill -0 "$immersive" 2>/dev/null; then
    fail "a press on another window did not close the immersive view"
  else
    pass "a press on another window closes it too"
  fi
else
  fail "the immersive view closed before a press outside it"
fi
kill "$other" "$immersive" 2>/dev/null || true
kill %2 %3 %4 2>/dev/null || true  # the test windows (%1 is GNOME Shell)

# The bottom-right corner: pushing the pointer against it opens the immersive view, as
# GNOME Shell's top-left corner opens the overview. The pointer moves as a remote
# desktop session would move it (Mutter's RemoteDesktop input).
push_pointer() {
  python3 - "$@" <<'PY'
import sys, time
from gi.repository import Gio, GLib
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
def call(path, iface, method, params=None):
    return bus.call_sync('org.gnome.Mutter.RemoteDesktop', path, iface, method, params, None,
                         Gio.DBusCallFlags.NONE, 5000).unpack()
session, = call('/org/gnome/Mutter/RemoteDesktop', 'org.gnome.Mutter.RemoteDesktop', 'CreateSession')
iface = 'org.gnome.Mutter.RemoteDesktop.Session'
call(session, iface, 'Start')
dx, dy, steps = (float(a) for a in sys.argv[1:])
for _ in range(int(steps)):
    call(session, iface, 'NotifyPointerMotionRelative', GLib.Variant('(dd)', (dx, dy)))
    time.sleep(0.016)
time.sleep(0.5)
call(session, iface, 'Stop')
PY
}
: > "$root/calls.log"
# To the top-left corner, then across the screen, without pushing.
push_pointer -40 -40 40 2>"$root/push.err" ||
  { fail "could not move the pointer: $(tail -1 "$root/push.err")"; exit 1; }
push_pointer 40 0 40
corner_calls=$(cat "$root/calls.log")
push_pointer 0 40 40  # down the right edge, into the corner and against it
for _ in $(seq 8); do [[ -s "$root/calls.log" && $(cat "$root/calls.log") != "$corner_calls" ]] && break; sleep 0.25; done
corner_calls=$(cat "$root/calls.log")
if [[ $corner_calls == *"--immersive"* && $(grep -c -- '--immersive' <<< "$corner_calls") == 1 ]]; then
  pass "pushing against the bottom-right corner opens the immersive view, once"
else
  fail "the bottom-right corner did not open the immersive view: ${corner_calls:-nothing launched}"
fi
# Another corner, chosen in Preferences: the bottom-left one, and not the bottom-right one.
gsettings --schemadir "$root/data/gnome-shell/extensions/$UUID/schemas" \
  set org.gnome.shell.extensions.gnome-ai-lens hot-corner-position bottom-left
sleep 1
push_pointer -40 -40 5  # out of the bottom-right corner, then against it again
push_pointer 40 40 10
sleep 0.5
if [[ $(grep -c -- '--immersive' "$root/calls.log") == 1 ]]; then
  pass "once another corner is chosen, the bottom-right one does nothing"
else
  fail "the bottom-right corner still opens the immersive view"
fi
push_pointer -40 0 40  # along the bottom edge, to the bottom-left corner and against it
for _ in $(seq 8); do (( $(grep -c -- '--immersive' "$root/calls.log") == 2 )) && break; sleep 0.25; done
if [[ $(grep -c -- '--immersive' "$root/calls.log") == 2 ]]; then
  pass "and the bottom-left corner opens it"
else
  fail "the bottom-left corner did not open the immersive view"
fi
gsettings --schemadir "$root/data/gnome-shell/extensions/$UUID/schemas" \
  set org.gnome.shell.extensions.gnome-ai-lens hot-corner-position top-right
sleep 1
push_pointer 40 0 40   # along the bottom edge, to the right one
push_pointer 0 -40 40  # up the right edge, to the top-right corner and against it
for _ in $(seq 8); do (( $(grep -c -- '--immersive' "$root/calls.log") == 3 )) && break; sleep 0.25; done
if [[ $(grep -c -- '--immersive' "$root/calls.log") == 3 ]]; then
  pass "and so does the top-right one, once chosen"
else
  fail "the top-right corner did not open the immersive view"
fi

if grep -qiE "JS ERROR|gnome-ai-lens@arocca.local.*(error|warning)|Gjs-WARNING" "$root/shell.log"; then
  fail "errors in the GNOME Shell log:"; grep -iE "JS ERROR|Gjs-WARNING" "$root/shell.log" | head
else
  pass "no errors or warnings in the GNOME Shell log"
fi
exit "$status"
