"""Atajos globales. Los registra la extensión de GNOME Shell y viven en su schema."""

from pathlib import Path

from gi.repository import Gio, GLib

EXTENSION_UUID = 'claude-lens@arocca.local'
SCHEMA_ID = 'org.gnome.shell.extensions.claude-lens'
# (clave del schema, descripción)
SHORTCUTS = [
    ('capture-shortcut', 'Marcar zona de pantalla'),
    ('chat-shortcut', 'Mostrar u ocultar el chat'),
]


def extension_settings():
    """Gio.Settings de la extensión, o None si no está instalada.

    Las extensiones traen el schema compilado en su propia carpeta; si no, se busca
    en los schemas del sistema.
    """
    default = Gio.SettingsSchemaSource.get_default()
    for base in (GLib.get_user_data_dir(), *GLib.get_system_data_dirs()):
        folder = Path(base) / 'gnome-shell' / 'extensions' / EXTENSION_UUID / 'schemas'
        if (folder / 'gschemas.compiled').exists():
            source = Gio.SettingsSchemaSource.new_from_directory(str(folder), default, False)
            schema = source.lookup(SCHEMA_ID, False)
            if schema:
                return Gio.Settings.new_full(schema, None, None)
    schema = default.lookup(SCHEMA_ID, True) if default else None
    return Gio.Settings.new_full(schema, None, None) if schema else None
