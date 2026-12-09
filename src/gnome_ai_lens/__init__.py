"""GNOME AI Lens: select something on screen and ask Claude about it, from GNOME.

The app runs in the background and talks to a `claude -p` process (Claude Code)
in stream-json mode. The GNOME Shell extension captures the selected area and
hands it over with `gnome-ai-lens --image <png>`.
"""

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Pango', '1.0')
gi.require_version('Adw', '1')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Graphene', '1.0')

__version__ = '0.4.0'
