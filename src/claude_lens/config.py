"""Identificadores, rutas y la configuración del usuario (config.json)."""

import json
import logging
import os
import shutil
from pathlib import Path

from gi.repository import GLib

log = logging.getLogger(__name__)
APP_ID = 'local.arocca.ClaudeLens'
CONFIG_PATH = Path(GLib.get_user_config_dir()) / 'claude-lens' / 'config.json'
HISTORY_DIR = Path(GLib.get_user_data_dir()) / 'claude-lens' / 'history'

DEFAULT_CONFIG = {
    # Modelo de Claude Code ("opus", "sonnet", "haiku" o un id); None = el tuyo.
    'model': None,
    # Herramientas que corren sin preguntar; el resto pide permiso en la ventana.
    'auto_allow': ['Read', 'Glob', 'Grep', 'WebSearch', 'WebFetch'],
    # Carpeta donde trabaja Claude.
    'workdir': '~',
    # False: sin servidores MCP (arranca más rápido).
    'mcp': False,
    # Lado máximo, en píxeles, de las capturas que se envían.
    'max_image_side': 2000,
    # Minutos sin uso antes de cerrar Claude Code (se retoma con --resume); 0 = nunca.
    'idle_minutes': 10,
}


def load_config(path=CONFIG_PATH):
    """La configuración del usuario sobre los valores por defecto. Crea el archivo si falta."""
    config = dict(DEFAULT_CONFIG)
    try:
        config.update(json.loads(path.read_text()))
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULT_CONFIG, indent=2) + '\n')
    except (OSError, ValueError) as error:
        log.warning('no se pudo leer %s: %s', path, error)
    return config


def save_config(config, path=CONFIG_PATH):
    """Guardar (de forma atómica) las claves conocidas de la configuración."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({k: config.get(k) for k in DEFAULT_CONFIG}, indent=2,
                              ensure_ascii=False) + '\n')
    os.replace(tmp, path)


def claude_bin():
    """El ejecutable de Claude Code. CLAUDE_LENS_CLAUDE lo reemplaza (lo usan los tests)."""
    override = os.environ.get('CLAUDE_LENS_CLAUDE')
    if override:
        return override
    found = shutil.which('claude')
    if found:
        return found
    # GNOME Shell lanza la app sin ~/.local/bin en el PATH.
    local = Path.home() / '.local' / 'bin' / 'claude'
    return str(local) if local.exists() else 'claude'


def os_name():
    try:
        for line in Path('/etc/os-release').read_text().splitlines():
            if line.startswith('PRETTY_NAME='):
                return line.split('=', 1)[1].strip('"')
    except OSError:
        pass
    return 'Linux'
