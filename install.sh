#!/usr/bin/env bash
# Installs GNOME AI Lens for the current user (~/.local), without sudo.
# User-facing messages are in Spanish, like the application.
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"

PREFIX="${PREFIX:-$HOME/.local}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
MAKE_ARGS=(PREFIX="$PREFIX" AUTOSTARTDIR="$CONFIG_HOME/autostart"
           EXTENSIONDIR="$DATA_HOME/gnome-shell/extensions")
UUID=gnome-ai-lens@arocca.local
APP_PATTERN='^python3 -m gnome_ai_lens'  # anchored so it never matches other commands

bold=$'\e[1m'; green=$'\e[32m'; yellow=$'\e[33m'; red=$'\e[31m'; reset=$'\e[0m'
info() { printf '%s==>%s %s\n' "$bold" "$reset" "$*"; }
ok()   { printf '%s  ✓%s %s\n' "$green" "$reset" "$*"; }
warn() { printf '%s  !%s %s\n' "$yellow" "$reset" "$*"; }
die()  { printf '%serror:%s %s\n' "$red" "$reset" "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
Instala GNOME AI Lens para el usuario actual (~/.local), sin privilegios de administrador.

  ./install.sh               Instala o actualiza.
  ./install.sh --uninstall   Desinstala. Se conservan la configuración y el historial.
USAGE
}

refresh_caches() {
  gtk4-update-icon-cache -qtf "$PREFIX/share/icons/hicolor" 2>/dev/null || true
  update-desktop-database -q "$PREFIX/share/applications" 2>/dev/null || true
}

stop_app() {
  pkill -f "$APP_PATTERN" 2>/dev/null || true
}

# Until version 0.4 the project was called Claude Lens (and in 0.2 it was a single
# claude_lens.py file). Move its configuration, history and shortcuts to the new
# name and remove its files, so both versions are never installed side by side.
LEGACY_UUID=claude-lens@arocca.local
LEGACY_APP_ID=local.arocca.ClaudeLens
LEGACY_SETTINGS=/org/gnome/shell/extensions/claude-lens/
NEW_SETTINGS=/org/gnome/shell/extensions/gnome-ai-lens/

move_legacy_dir() {
  local old=$1 new=$2
  [[ -e $old && ! -e $new ]] || return 0
  mkdir -p "$(dirname "$new")"
  mv "$old" "$new"
  ok "Datos de Claude Lens trasladados a $new"
}

migrate_legacy() {
  pkill -f '^python3 -m claude_lens' 2>/dev/null || true
  pkill -f "^python3 $DATA_HOME/claude-lens/claude_lens.py" 2>/dev/null || true

  move_legacy_dir "$CONFIG_HOME/claude-lens" "$CONFIG_HOME/gnome-ai-lens"
  move_legacy_dir "$DATA_HOME/claude-lens/history" "$DATA_HOME/gnome-ai-lens/history"

  if command -v dconf >/dev/null; then
    local settings
    settings=$(dconf dump "$LEGACY_SETTINGS" 2>/dev/null || true)
    if [[ -n $settings && -z $(dconf dump "$NEW_SETTINGS" 2>/dev/null || true) ]]; then
      dconf load "$NEW_SETTINGS" <<<"$settings"
      ok "Atajos de teclado de Claude Lens conservados"
    fi
    dconf reset -f "$LEGACY_SETTINGS" 2>/dev/null || true
  fi

  local enabled
  enabled=$(gsettings get org.gnome.shell enabled-extensions 2>/dev/null || true)
  if [[ $enabled == *"'$LEGACY_UUID'"* ]]; then
    gnome-extensions disable "$LEGACY_UUID" 2>/dev/null || true
    gsettings set org.gnome.shell enabled-extensions \
      "$(python3 -c 'import ast, sys
items = ast.literal_eval(sys.argv[1].replace("@as ", ""))
print([item for item in items if item != sys.argv[2]])' "$enabled" "$LEGACY_UUID")"
  fi

  if [[ -e $PREFIX/bin/claude-lens || -d $DATA_HOME/gnome-shell/extensions/$LEGACY_UUID ]]; then
    ok "Instalación anterior de Claude Lens eliminada"
  fi
  rm -rf "$PREFIX/lib/claude-lens" "$DATA_HOME/gnome-shell/extensions/$LEGACY_UUID" \
         "$DATA_HOME/claude-lens/claude_lens.py" "$DATA_HOME/claude-lens/__pycache__"
  rm -f "$PREFIX/bin/claude-lens" \
        "$PREFIX/share/applications/$LEGACY_APP_ID.desktop" \
        "$CONFIG_HOME/autostart/$LEGACY_APP_ID.desktop" \
        "$PREFIX/share/icons/hicolor/scalable/apps/$LEGACY_APP_ID.svg" \
        "$PREFIX/share/icons/hicolor/symbolic/apps/$LEGACY_APP_ID-symbolic.svg"
  rmdir "$DATA_HOME/claude-lens" 2>/dev/null || true
}

uninstall() {
  info "Desinstalando GNOME AI Lens"
  gnome-extensions disable "$UUID" 2>/dev/null || true
  stop_app
  make -s uninstall "${MAKE_ARGS[@]}"
  rm -rf "$DATA_HOME/gnome-ai-lens/live"
  refresh_caches
  ok "Desinstalación completa. Se conservan la configuración ($CONFIG_HOME/gnome-ai-lens)"
  ok "y el historial ($DATA_HOME/gnome-ai-lens/history); pueden eliminarse manualmente."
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
    ok "matplotlib (fórmulas LaTeX y gráficos como imagen)"
  else
    warn "Sin matplotlib, las fórmulas LaTeX se muestran como texto y los gráficos como tabla: sudo pacman -S python-matplotlib"
  fi

  if python3 -c "import gi; gi.require_version('GtkSource', '5')" 2>/dev/null; then
    ok "GtkSourceView 5 (resaltado de sintaxis en el código)"
  else
    warn "Sin GtkSourceView 5, el código se muestra sin resaltado: sudo pacman -S gtksourceview5"
  fi

  if python3 -c "import gi; gi.require_version('Spelling', '1')" 2>/dev/null \
     && compgen -G '/usr/share/hunspell/*.dic' >/dev/null; then
    ok "libspelling (corrección ortográfica)"
  else
    warn "Sin libspelling y un diccionario, no hay corrección ortográfica: sudo pacman -S libspelling hunspell hunspell-es_ar"
  fi

  local agents=0
  if command -v claude >/dev/null || [[ -x "$HOME/.local/bin/claude" ]]; then
    ok "Claude Code"
    agents=$((agents + 1))
  else
    warn "No se encontró Claude Code (claude): solo estará disponible ChatGPT."
  fi
  if command -v codex >/dev/null || [[ -x "$HOME/.local/bin/codex" ]]; then
    ok "Codex CLI (ChatGPT)"
    agents=$((agents + 1))
  else
    warn "No se encontró Codex CLI (codex): ChatGPT no estará disponible. Para usarlo: sudo pacman -S openai-codex y codex login"
  fi
  ((agents > 0)) || die "se necesita Claude Code (https://claude.com/claude-code) o Codex CLI, instalado y con la sesión iniciada."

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

# GNOME Shell caches an extension's modules by path, so a new version normally
# loads on the next login. Loaded from a new directory, its modules are read
# again: copy it to one and print the Looking Glass line that swaps it in.
live_reload_command() {
  local live="$DATA_HOME/gnome-ai-lens/live" dir
  dir="$live/$(date +%s)"
  # Keep the newest copy (it may be the one running now); drop older ones.
  if [[ -d $live ]]; then
    find "$live" -mindepth 1 -maxdepth 1 -type d | sort | head -n -1 | xargs -r rm -rf
  fi
  mkdir -p "$dir"
  cp -R "$DATA_HOME/gnome-shell/extensions/$UUID" "$dir/"
  printf '%s' "const em = Main.extensionManager; const old = em.lookup('$UUID'); " \
    "await em.unloadExtension(old); const ext = em.createExtensionObject('$UUID', " \
    "Gio.File.new_for_path('$dir/$UUID'), old.type); ext.metadata.version = old.metadata.version; " \
    "await em.loadExtension(ext); ext.state === 1 ? 'GNOME AI Lens actualizada' : ext.error"
}

enable_extension() {
  if gnome-extensions info "$UUID" >/dev/null 2>&1; then
    gnome-extensions enable "$UUID"
    ok "Extensión actualizada. Los cambios se aplican al volver a iniciar sesión o, sin cerrarla,"
    ok "con Alt+F2 → lg → Enter, pegando esta línea en la consola y pulsando Enter:"
    printf '\n%s\n\n' "$(live_reload_command)"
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
  migrate_legacy
  make -s install "${MAKE_ARGS[@]}"
  refresh_caches
  ok "gnome-ai-lens en $PREFIX/bin; inicio automático en $CONFIG_HOME/autostart"
  enable_extension
  setsid -f "$PREFIX/bin/gnome-ai-lens" --background >/dev/null 2>&1
  ok "GNOME AI Lens en ejecución en segundo plano"
  echo
  ok "${bold}Instalación completa.${reset} Super+Shift+A: seleccionar una zona · Super+Shift+C: abrir el lanzador"
}

case "${1:-}" in
  --uninstall|-u) uninstall ;;
  ""|--install)   install ;;
  -h|--help)      usage ;;
  *)              die "opción desconocida: $1 (consulte --help)" ;;
esac
