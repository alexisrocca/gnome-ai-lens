"""Request a screen capture.

On Wayland an app cannot capture the screen by itself. The GNOME Shell extension
is asked first (the same selector as the shortcut); if it is not available, the
GNOME screenshot portal is used, which shows its own dialog.
"""

import uuid

from gi.repository import Gio, GLib

SHELL_BUS = 'local.arocca.GnomeAILensShell'
SHELL_PATH = '/local/arocca/GnomeAILensShell'
SHELL_IFACE = 'local.arocca.GnomeAILensShell'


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
