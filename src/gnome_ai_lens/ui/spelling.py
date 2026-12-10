"""The composer's text view, with spell checking when libspelling and a dictionary for
the user's language are installed (it needs GtkSourceView too)."""

import gi
from gi.repository import Adw, GLib, Gtk

from .widgets.common import GtkSource

try:  # optional
    gi.require_version('Spelling', '1')
    from gi.repository import Spelling
except (ImportError, ValueError):
    Spelling = None


def _checker():
    """The spell checker, or None without a dictionary for the language."""
    if Spelling is None or GtkSource is None:
        return None
    # Enchant warns on stderr about each backend that is not installed.
    handler = GLib.log_set_handler('libenchant', GLib.LogLevelFlags.LEVEL_WARNING,
                                   lambda *args: None, None)
    try:
        if hasattr(Spelling, 'init'):
            Spelling.init()
        checker = Spelling.Checker.get_default()
        return checker if checker.get_language() else None
    finally:
        GLib.log_remove_handler('libenchant', handler)


def input_view(**properties):
    """(text view, spelling adapter or None). The adapter must be kept alive."""
    checker = _checker()
    if checker is None:
        return Gtk.TextView(**properties), None
    buffer = GtkSource.Buffer(highlight_syntax=False, highlight_matching_brackets=False)
    view = GtkSource.View(buffer=buffer, **properties)
    manager = GtkSource.StyleSchemeManager.get_default()
    style = Adw.StyleManager.get_default()

    def follow_theme(*_args):
        buffer.set_style_scheme(manager.get_scheme('Adwaita-dark' if style.get_dark()
                                                   else 'Adwaita'))

    style.connect('notify::dark', follow_theme)
    follow_theme()
    adapter = Spelling.TextBufferAdapter.new(buffer, checker)
    view.set_extra_menu(adapter.get_menu_model())
    view.insert_action_group('spelling', adapter)
    adapter.set_enabled(True)
    return view, adapter
