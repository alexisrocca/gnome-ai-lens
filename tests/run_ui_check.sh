#!/usr/bin/env bash
# Corre tests/ui_check.py en un mutter headless con su propio D-Bus: no abre
# ventanas en tu escritorio ni toca tu configuración. Requiere mutter.
#
#   tests/run_ui_check.sh                 prueba
#   SCREENSHOTS=dir tests/run_ui_check.sh  además guarda capturas en dir
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")/.."
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
if [[ -n "${SCREENSHOTS:-}" ]]; then
  mkdir -p "$SCREENSHOTS"
  SCREENSHOTS=$(readlink -f "$SCREENSHOTS")
  export SCREENSHOTS
fi

if [[ -z "${CLAUDE_LENS_IN_BUS:-}" ]]; then
  command -v mutter >/dev/null || { echo "Falta mutter para la prueba de interfaz." >&2; exit 1; }
  CLAUDE_LENS_IN_BUS=1 exec dbus-run-session -- "$0" "$@"
fi

display="claude-lens-check-$$"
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
