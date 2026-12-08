"""Pedir una captura de pantalla.

En Wayland una app no puede capturar la pantalla por su cuenta. Primero se le
pide a la extensión de GNOME Shell (el mismo selector que el atajo); si no está,
se usa el portal de capturas de GNOME, que muestra su propio diálogo.
"""

import uuid

from gi.repository import Gio, GLib

SHELL_BUS = 'local.arocca.ClaudeLensShell'
SHELL_PATH = '/local/arocca/ClaudeLensShell'
SHELL_IFACE = 'local.arocca.ClaudeLensShell'


def shell_capture(bus, on_unavailable):
    """Pedirle la captura a la extensión. Ella lanza `claude-lens --image` con el resultado."""
    def done(conn, result):
        try:
            conn.call_finish(result)
        except GLib.Error:
            on_unavailable()

    bus.call(SHELL_BUS, SHELL_PATH, SHELL_IFACE, 'Capture', None, None,
             Gio.DBusCallFlags.NONE, 2000, None, done)


def portal_capture(bus, on_done):
    """Captura interactiva por xdg-desktop-portal; on_done(ruta o None)."""
    token = 'claudelens' + uuid.uuid4().hex[:8]
    sender = bus.get_unique_name()[1:].replace('.', '_')
    request_path = f'/org/freedesktop/portal/desktop/request/{sender}/{token}'
    subscription = []

    def on_response(conn, _sender, _path, _iface, _signal, params):
        conn.signal_unsubscribe(subscription[0])
        code, results = params.unpack()
        uri = results.get('uri') if code == 0 else None
        on_done(Gio.File.new_for_uri(uri).get_path() if uri else None)

    # Suscribirse antes de llamar, para no perder la respuesta.
    subscription.append(bus.signal_subscribe(
        'org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request', 'Response',
        request_path, None, Gio.DBusSignalFlags.NONE, on_response))
    bus.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
             'org.freedesktop.portal.Screenshot', 'Screenshot',
             GLib.Variant('(sa{sv})', ('', {'handle_token': GLib.Variant('s', token),
                                            'interactive': GLib.Variant('b', True)})),
             None, Gio.DBusCallFlags.NONE, -1, None, None)
