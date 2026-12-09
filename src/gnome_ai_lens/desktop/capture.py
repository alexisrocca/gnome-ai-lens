"""Request a screen capture.

On Wayland an app cannot capture the screen by itself. The GNOME Shell extension
is asked first (the same selector as the shortcut); if it is not available, the
GNOME screenshot portal is used, which shows its own dialog.

The extension can also list the open windows and capture one of them, or the whole
screen, without any selection (only while the chat has focus).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from gi.repository import Gio, GLib

SHELL_BUS = 'local.arocca.GnomeAILensShell'
SHELL_PATH = '/local/arocca/GnomeAILensShell'
SHELL_IFACE = 'local.arocca.GnomeAILensShell'
SCREEN_SOURCE = 'Pantalla completa'
_TIMEOUT_MS = 5000
# The extension is not running, or is older than this app (GNOME Shell loads a new
# version of an extension only on the next login).
_MISSING = ('org.freedesktop.DBus.Error.ServiceUnknown', 'org.freedesktop.DBus.Error.UnknownMethod',
            'org.freedesktop.DBus.Error.NameHasNoOwner')
MISSING_MESSAGE = ('Hace falta la extensión de GNOME AI Lens en GNOME Shell. Si recién se instaló '
                   'o actualizó, se carga al cerrar sesión y volver a ingresar.')


@dataclass(frozen=True)
class OpenWindow:
    id: int
    app: str
    title: str
    app_id: str  # desktop file id ('' if unknown), to find its icon

    @property
    def label(self) -> str:
        return self.title if not self.app or self.title == self.app else f'{self.app} — {self.title}'


Done = Callable[[object, str | None], None]  # (result, error message)


def shell_capture(bus, on_unavailable):
    """Ask the extension for a capture. It launches `gnome-ai-lens --image` with the result."""
    def done(conn, result):
        try:
            conn.call_finish(result)
        except GLib.Error:
            on_unavailable()

    bus.call(SHELL_BUS, SHELL_PATH, SHELL_IFACE, 'Capture', None, None,
             Gio.DBusCallFlags.NONE, 2000, None, done)


def portal_capture(bus, on_done):
    """Interactive capture through xdg-desktop-portal; on_done(path or None)."""
    token = 'gnomeailens' + uuid.uuid4().hex[:8]
    sender = bus.get_unique_name()[1:].replace('.', '_')
    request_path = f'/org/freedesktop/portal/desktop/request/{sender}/{token}'
    subscription = []

    def on_response(conn, _sender, _path, _iface, _signal, params):
        conn.signal_unsubscribe(subscription[0])
        code, results = params.unpack()
        uri = results.get('uri') if code == 0 else None
        on_done(Gio.File.new_for_uri(uri).get_path() if uri else None)

    # Subscribe before calling so the response is not missed.
    subscription.append(bus.signal_subscribe(
        'org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request', 'Response',
        request_path, None, Gio.DBusSignalFlags.NONE, on_response))
    bus.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
             'org.freedesktop.portal.Screenshot', 'Screenshot',
             GLib.Variant('(sa{sv})', ('', {'handle_token': GLib.Variant('s', token),
                                            'interactive': GLib.Variant('b', True)})),
             None, Gio.DBusCallFlags.NONE, -1, None, None)


def error_message(error: GLib.Error) -> str:
    """A readable reason for a failed call to the extension."""
    remote = Gio.DBusError.get_remote_error(error)
    if remote in _MISSING:
        return MISSING_MESSAGE
    return re.sub(r'^GDBus\.Error:[\w.]+: ', '', error.message)


def _call(bus, method: str, params, on_done: Done, unpack: Callable) -> None:
    def done(conn, result):
        try:
            value = conn.call_finish(result).unpack()
        except GLib.Error as error:
            on_done(None, error_message(error))
            return
        on_done(unpack(value), None)

    bus.call(SHELL_BUS, SHELL_PATH, SHELL_IFACE, method, params, None,
             Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None, done)


def list_windows(bus, on_done: Done) -> None:
    """on_done(list of OpenWindow, most recently used first, or None; error)."""
    _call(bus, 'ListWindows', None, on_done,
          lambda value: [OpenWindow(*window) for window in value[0]])


def capture_window(bus, window_id: int, on_done: Done) -> None:
    """on_done((png path, source) or None; error)."""
    _call(bus, 'CaptureWindow', GLib.Variant('(t)', (window_id,)), on_done, tuple)


def capture_screen(bus, on_done: Done) -> None:
    """on_done((png path, source) or None; error). The chat is left out of the capture."""
    _call(bus, 'CaptureScreen', None, on_done, lambda value: (value[0], SCREEN_SOURCE))
