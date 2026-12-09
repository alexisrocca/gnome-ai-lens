"""Claude Lens: marcá algo en pantalla y preguntale a Claude, desde GNOME.

La app vive en segundo plano y conversa con un proceso `claude -p` (Claude Code)
en modo stream-json. La extensión de GNOME Shell captura la zona marcada y se la
pasa con `claude-lens --image <png>`.
"""

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Pango', '1.0')
gi.require_version('Adw', '1')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Graphene', '1.0')

__version__ = '0.4.0'
