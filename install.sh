#!/usr/bin/env bash
# Installs Claude Lens for the current user (~/.local), without sudo.
# User-facing messages are in Spanish, like the application.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"

PREFIX="${PREFIX:-$HOME/.local}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
MAKE_ARGS=(PREFIX="$PREFIX" AUTOSTARTDIR="$CONFIG_HOME/autostart"
           EXTENSIONDIR="$DATA_HOME/gnome-shell/extensions")
UUID=claude-lens@arocca.local
APP_PATTERN='^python3 -m claude_lens'  # anchored so it never matches other commands

bold=$'\e[1m'; green=$'\e[32m'; yellow=$'\e[33m'; red=$'\e[31m'; reset=$'\e[0m'
info() { printf '%s==>%s %s\n' "$bold" "$reset" "$*"; }
ok()   { printf '%s  ✓%s %s\n' "$green" "$reset" "$*"; }
warn() { printf '%s  !%s %s\n' "$yellow" "$reset" "$*"; }
die()  { printf '%serror:%s %s\n' "$red" "$reset" "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
Instala Claude Lens para el usuario actual (~/.local), sin privilegios de administrador.

  ./install.sh               Instala o actualiza.
  ./install.sh --uninstall   Desinstala. Se conservan la configuración y el historial.
USAGE
}

refresh_caches() {
  gtk4-update-icon-cache -qtf "$PREFIX/share/icons/hicolor" 2>/dev/null || true
  update-desktop-database -q "$PREFIX/share/applications" 2>/dev/null || true
}

stop_app() {
  # Version 0.2 was a single file: claude_lens.py.
  pkill -f "$APP_PATTERN" 2>/dev/null || true
  pkill -f "^python3 $DATA_HOME/claude-lens/claude_lens.py" 2>/dev/null || true
}

remove_old_layout() {
  rm -f "$DATA_HOME/claude-lens/claude_lens.py"
  rm -rf "$DATA_HOME/claude-lens/__pycache__"
}

uninstall() {
  info "Desinstalando Claude Lens"
  gnome-extensions disable "$UUID" 2>/dev/null || true
  stop_app
  make -s uninstall "${MAKE_ARGS[@]}"
  remove_old_layout
  refresh_caches
  ok "Desinstalación completa. Se conservan la configuración ($CONFIG_HOME/claude-lens)"
  ok "y el historial ($DATA_HOME/claude-lens/history); pueden eliminarse manualmente."
}

check_deps() {
  info "Verificando dependencias"
  python3 - <<'PY' 2>/dev/null || die "no se encontraron GTK 4 ni libadwaita para Python.
       En Arch:  sudo pacman -S --needed python-gobject gtk4 libadwaita"
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: F401
PY
  ok "GTK 4 y libadwaita"

  if python3 -c 'import matplotlib.mathtext' 2>/dev/null; then
    ok "matplotlib (fórmulas LaTeX como imagen)"
  else
    warn "Sin matplotlib, las fórmulas LaTeX se muestran como texto: sudo pacman -S python-matplotlib"
  fi

  if command -v claude >/dev/null || [[ -x "$HOME/.local/bin/claude" ]]; then
    ok "Claude Code"
  else
    die "no se encontró Claude Code (claude). Instálelo e inicie sesión: https://claude.com/claude-code"
  fi

  local shell_version
  shell_version=$(gnome-shell --version 2>/dev/null | grep -o '[0-9]\+' | head -1 || true)
  if [[ -z $shell_version ]]; then
    warn "No se encontró GNOME Shell: el chat funcionará, pero no el atajo ni la captura de pantalla."
  elif ((shell_version < 49 || shell_version > 51)); then
    warn "La extensión está probada en GNOME 49 a 51; la versión instalada es GNOME $shell_version."
  else
    ok "GNOME Shell $shell_version"
  fi
}

enable_extension() {
  if gnome-extensions info "$UUID" >/dev/null 2>&1; then
    gnome-extensions enable "$UUID"
    ok "Extensión activada (si ya estaba activa, los cambios se aplican al volver a iniciar sesión)"
  else
    # GNOME Shell does not know it yet: leave it enabled for the next login.
    local enabled
    enabled=$(gsettings get org.gnome.shell enabled-extensions)
    if [[ $enabled != *"'$UUID'"* ]]; then
      gsettings set org.gnome.shell enabled-extensions \
        "$(python3 -c 'import ast, sys
items = ast.literal_eval(sys.argv[1].replace("@as ", ""))
print(items + [sys.argv[2]])' "$enabled" "$UUID")"
    fi
    warn "Cierre sesión y vuelva a ingresar para que GNOME Shell cargue la extensión."
  fi
}

install() {
  check_deps
  info "Instalando en $PREFIX"
  stop_app
  remove_old_layout
  make -s install "${MAKE_ARGS[@]}"
  refresh_caches
  ok "claude-lens en $PREFIX/bin; inicio automático en $CONFIG_HOME/autostart"
  enable_extension
  setsid -f "$PREFIX/bin/claude-lens" --background >/dev/null 2>&1
  ok "Claude Lens en ejecución en segundo plano"
  echo
  ok "${bold}Instalación completa.${reset} Super+Shift+A: seleccionar una zona · Super+Shift+C: mostrar el chat"
}

case "${1:-}" in
  --uninstall|-u) uninstall ;;
  ""|--install)   install ;;
  -h|--help)      usage ;;
  *)              die "opción desconocida: $1 (consulte --help)" ;;
esac
