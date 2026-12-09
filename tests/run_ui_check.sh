#!/usr/bin/env bash
# Runs tests/ui_check.py in a headless mutter with its own D-Bus: it opens no
# windows on the desktop and does not touch the user's configuration. Needs mutter.
#
#   tests/run_ui_check.sh                  run the test
#   SCREENSHOTS=dir tests/run_ui_check.sh  also save screenshots to dir
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")/.."
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
if [[ -n "${SCREENSHOTS:-}" ]]; then
  mkdir -p "$SCREENSHOTS"
  SCREENSHOTS=$(readlink -f "$SCREENSHOTS")
  export SCREENSHOTS
fi

if [[ -z "${GNOME_AI_LENS_IN_BUS:-}" ]]; then
  command -v mutter >/dev/null || { echo "mutter is required for the UI test." >&2; exit 1; }
  GNOME_AI_LENS_IN_BUS=1 exec dbus-run-session -- "$0" "$@"
fi

display="gnome-ai-lens-check-$$"
mutter --headless --wayland --no-x11 --virtual-monitor 1000x820 \
       --wayland-display="$display" >/dev/null 2>&1 &
mutter_pid=$!
trap 'kill $mutter_pid 2>/dev/null || true' EXIT
for _ in $(seq 50); do
  [[ -S "${XDG_RUNTIME_DIR:-/run/user/$UID}/$display" ]] && break
  sleep 0.1
done

WAYLAND_DISPLAY="$display" GDK_BACKEND=wayland GTK_A11Y=none \
  python3 tests/ui_check.py 2> >(grep -vE 'Notifications|a11y|atspi|portal|DeprecationWarning|get_event_loop_policy' >&2)
