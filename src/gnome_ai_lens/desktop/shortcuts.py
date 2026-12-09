"""Global shortcuts. The GNOME Shell extension registers them and they live in its schema."""

from pathlib import Path

from gi.repository import Gio, GLib

EXTENSION_UUID = 'gnome-ai-lens@arocca.local'
SCHEMA_ID = 'org.gnome.shell.extensions.gnome-ai-lens'
# (schema key, description)
SHORTCUTS = [
    ('capture-shortcut', 'Marcar zona de pantalla'),
    ('chat-shortcut', 'Mostrar u ocultar el chat'),
]


def extension_settings():
    """The extension's Gio.Settings, or None if it is not installed.

    Extensions ship their compiled schema in their own directory; otherwise the
    system schemas are searched.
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
