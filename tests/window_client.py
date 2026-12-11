"""A plain window for the GNOME Shell check: `window_client.py APP_ID TITLE WIDTH HEIGHT
[maximized]`.

Stands in for an app the user has open (or, with GNOME AI Lens's app id, for its
chat window or its launcher) so the extension can list, capture or place it.
"""

import sys

import gi

gi.require_version('Gtk', '4.0')
from gi.repository import Gio, Gtk  # noqa: E402

app_id, title, width, height = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
# Not unique: the launcher can open while a window with the same id (the chat) is open.
app = Gtk.Application(application_id=app_id, flags=Gio.ApplicationFlags.NON_UNIQUE)
maximized = sys.argv[5:6] == ['maximized']
app.connect('activate', lambda a: Gtk.ApplicationWindow(
    application=a, title=title, default_width=width, default_height=height,
    maximized=maximized).present())
app.run([sys.argv[0]])
