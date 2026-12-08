#!/usr/bin/env bash
# Carga la extensión en un GNOME Shell headless totalmente aislado (HOME, datos,
# configuración, runtime y D-Bus propios) y le pide una captura por D-Bus.
# La selección con el mouse se reemplaza por un rectángulo fijo y claude-lens
# por un registro de sus argumentos. Requiere gnome-shell.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")/.."
UUID=claude-lens@arocca.local

if [[ -z "${CLAUDE_LENS_IN_BUS:-}" ]]; then
  command -v gnome-shell >/dev/null || { echo "Falta gnome-shell." >&2; exit 1; }
  root=$(mktemp -d /tmp/clsh.XXXX)   # corto: el socket de Wayland tiene límite de 108 bytes
  cleanup() {
    # El portal de documentos y gvfs montan FUSE en el runtime aislado: desmontar antes de borrar.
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
      "$ext/extension.js"
  sed "s|@BINDIR@|$root/home/.local/bin|" data/local.arocca.ClaudeLens.desktop.in \
      > "$root/data/applications/local.arocca.ClaudeLens.desktop"
  printf '#!/bin/sh\necho "$* | token=${XDG_ACTIVATION_TOKEN:+sí}" >> %s/calls.log\n' "$root" \
      > "$root/home/.local/bin/claude-lens"
  chmod +x "$root/home/.local/bin/claude-lens"
  printf "[org/gnome/shell]\nenabled-extensions=['%s']\ndisable-user-extensions=false\n" "$UUID" \
      > "$root/config/glib-2.0/settings/keyfile"
  status=0
  HOME="$root/home" XDG_DATA_HOME="$root/data" XDG_CONFIG_HOME="$root/config" \
    XDG_RUNTIME_DIR="$root/run" GSETTINGS_BACKEND=keyfile CLAUDE_LENS_IN_BUS="$root" \
    dbus-run-session -- "$0" 2>/dev/null || status=$?
  exit "$status"
fi

root=$CLAUDE_LENS_IN_BUS
gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800 > "$root/shell.log" 2>&1 &
shell_pid=$!
trap 'kill $shell_pid 2>/dev/null || true' EXIT

fail() { echo "  ✗ $*"; status=1; }
pass() { echo "  ✓ $*"; }
status=0
for _ in $(seq 60); do
  gdbus introspect --session --dest local.arocca.ClaudeLensShell \
    --object-path /local/arocca/ClaudeLensShell >/dev/null 2>&1 && break
  sleep 0.5
done

echo "Extensión en GNOME Shell $(gnome-shell --version | grep -o '[0-9.]\+')"
if gdbus call --session --dest local.arocca.ClaudeLensShell --object-path /local/arocca/ClaudeLensShell \
     --method local.arocca.ClaudeLensShell.Capture >/dev/null 2>&1; then
  pass "exporta Capture() por D-Bus"
else
  fail "no exporta Capture() por D-Bus"
fi
for _ in $(seq 20); do [[ -s "$root/calls.log" ]] && break; sleep 0.25; done

call=$(cat "$root/calls.log" 2>/dev/null || true)
png=$(grep -o '/[^ ]*\.png' <<< "$call" || true)
[[ -n $png ]] && pass "lanzó claude-lens con la captura" || fail "no lanzó claude-lens ($call)"
if [[ -n $png ]] && python3 -c "
import sys, gi; gi.require_version('GdkPixbuf', '2.0'); from gi.repository import GdkPixbuf
p = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); sys.exit((p.get_width(), p.get_height()) != (400, 300))" "$png"; then
  pass "la captura es la zona marcada (400×300)"
else
  fail "la captura no tiene el tamaño de la zona"
fi
[[ $call == *"token=sí"* ]] && pass "con token de activación (la ventana puede tomar el foco)" \
                             || fail "sin token de activación"
if grep -qiE "JS ERROR|claude-lens@arocca.local.*(error|warning)|Gjs-WARNING" "$root/shell.log"; then
  fail "errores en el log de GNOME Shell:"; grep -iE "JS ERROR|Gjs-WARNING" "$root/shell.log" | head
else
  pass "sin errores ni avisos en el log de GNOME Shell"
fi
exit "$status"
