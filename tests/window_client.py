"""A plain window for the GNOME Shell check: `window_client.py APP_ID TITLE WIDTH HEIGHT`.

Stands in for an app the user has open (or, with GNOME AI Lens's app id, for its
chat window) so the extension can list and capture it.
"""

import sys

import gi

gi.require_version('Gtk', '4.0')
from gi.repository import Gtk  # noqa: E402

app_id, title, width, height = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
app = Gtk.Application(application_id=app_id)
app.connect('activate', lambda a: Gtk.ApplicationWindow(
    application=a, title=title, default_width=width, default_height=height).present())
app.run([sys.argv[0]])
