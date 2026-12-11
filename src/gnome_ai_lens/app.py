"""The application: a single background instance that receives captures on the command line.

    gnome-ai-lens [--image PNG [--source "App — Window"]]
                  [--show|--toggle|--immersive|--new|--background]

The first run keeps running (it starts with the session, with --background).
Later runs, such as the ones launched by the extension, forward their arguments and exit.
"""

import logging
import os
import sys

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import __version__
from .config import APP_ID, CONFIG_PATH, HISTORY_DIR, load_config
from .conversation import History
from .desktop.capture import (
    capture_screen,
    capture_window,
    list_windows,
    portal_capture,
    shell_capture,
)
from .ui.immersive import ImmersiveView
from .ui.preferences import PreferencesDialog
from .ui.window import LensWindow

OPTIONS = [
    ('image', GLib.OptionArg.STRING, 'Adjuntar una captura (PNG)', 'ARCHIVO'),
    ('source', GLib.OptionArg.STRING, 'De qué app o ventana es la captura', 'TEXTO'),
    ('show', GLib.OptionArg.NONE, 'Mostrar el chat', None),
    ('toggle', GLib.OptionArg.NONE, 'Mostrar u ocultar el chat', None),
    ('immersive', GLib.OptionArg.NONE, 'Abrir la vista inmersiva (o cerrar el chat si está al frente)', None),
    ('new', GLib.OptionArg.NONE, 'Empezar una conversación nueva', None),
    ('background', GLib.OptionArg.NONE, 'Iniciar sin mostrar la ventana', None),
    ('version', GLib.OptionArg.NONE, 'Mostrar la versión', None),
]


class LensApp(Adw.Application):
    def __init__(self, config_path=CONFIG_PATH, history_dir=HISTORY_DIR, prestart=True):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.config_path = config_path
        self.history_dir = history_dir
        self.prestart = prestart
        self.window = None
        self.immersive = None
        # Where a capture asked from the chat goes back to: 'window', 'immersive' or None
        # (none under way: one from the shortcut goes to the immersive view).
        self._capture_back = None
        for name, arg, description, arg_description in OPTIONS:
            self.add_main_option(name, 0, GLib.OptionFlags.NONE, arg, description, arg_description)

    def do_handle_local_options(self, options):
        if options.contains('version'):
            print(f'gnome-ai-lens {__version__}')
            return 0
        return -1  # continue: forward the command line to the primary instance

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()  # stay alive while the window is closed
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(os.path.dirname(__file__), 'ui', 'style.css'))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        for name, callback, accels in [
            ('show', lambda *a: self.present(), []),
            ('new', lambda *a: self.window.new_conversation(), ['<Control>n']),
            ('history', lambda *a: self.window.toggle_history(), ['F9', '<Control>h']),
            ('capture', lambda *a: self.capture(), ['<Control><Shift>a']),
            ('preferences', lambda *a: self.show_preferences(), ['<Control>comma']),
            ('quit', lambda *a: self.quit_all(), ['<Control>q']),
        ]:
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            self.add_action(action)
            self.set_accels_for_action(f'app.{name}', accels)

        self.window = LensWindow(self, load_config(self.config_path), self.config_path,
                                 History(self.history_dir))
        if self.prestart:
            # Start Claude Code ahead of time so the first reply does not have to wait.
            GLib.timeout_add_seconds(2, self._prestart)

    def _prestart(self):
        self.window.controller.prestart()
        return GLib.SOURCE_REMOVE

    def do_command_line(self, command_line):
        opts = command_line.get_options_dict().end().unpack()
        window = self.window
        if opts.get('new'):
            window.new_conversation()
        if opts.get('image'):
            path = opts['image']
            if not os.path.isabs(path):
                path = os.path.join(command_line.get_cwd() or '.', path)
            if self.attach_capture(path, opts.get('source', '')) == 'immersive':
                return 0
        if opts.get('immersive'):
            self.toggle_immersive()
            return 0
        if opts.get('toggle') and window.is_visible() and window.is_active():
            window.set_visible(False)
        elif not opts.get('background') or opts.get('image') or opts.get('show'):
            self.present()
        return 0

    def attach_capture(self, path, source=''):
        """Attach a capture and show the chat: where the capture was asked from, or, from
        the shortcut (or the panel), the immersive view, unless the chat is already open in
        its window. Returns where: 'window' (to be presented) or 'immersive'."""
        self.window.add_attachment(path, source)
        back = self._capture_back or ('window' if self.window.get_visible() else 'immersive')
        self._capture_back = None
        if back == 'immersive':
            self.immersive_view.open()
        return back

    @property
    def immersive_view(self):
        if self.immersive is None:
            self.immersive = ImmersiveView(self, self.window)
        return self.immersive

    @property
    def immersive_shown(self):
        return bool(self.immersive and self.immersive.get_visible())

    def present(self):
        """Show the chat in its window (taking it back from the immersive view)."""
        if self.immersive_shown:
            self.immersive.set_visible(False)
        self.window.present()
        self.window.focus_input()

    def toggle_immersive(self):
        """The chat shortcut: closes the chat or the immersive view if in front, focuses
        the immersive view if open behind, and otherwise opens it."""
        view = self.immersive_view
        if view.get_visible():
            if view.is_active():
                view.close()
            else:
                view.present()
        elif self.window.is_visible() and self.window.is_active():
            self.window.set_visible(False)
        else:
            view.open()

    def show_preferences(self):
        if not self.immersive_shown:
            self.present()
        PreferencesDialog(self.window).present(self.window.host)

    def notify_if_hidden(self, title, body):
        host = self.window.host
        if host.is_visible() and host.is_active():
            return
        notification = Gio.Notification.new(title)
        notification.set_body(body)
        notification.set_default_action('app.show')
        self.send_notification('gnome-ai-lens', notification)

    def capture(self):
        """Hide the chat (or the immersive view) and request a capture (from the extension
        or, if missing, the portal); then the chat comes back where it was."""
        self._capture_back = 'immersive' if self.immersive_shown else 'window'
        if self.immersive_shown:
            self.immersive.set_visible(False)
        self.window.set_visible(False)
        bus = self.get_dbus_connection()

        def from_portal(path):
            if path:
                self.window.add_attachment(path)
            back, self._capture_back = self._capture_back, None
            if back == 'immersive':
                self.immersive_view.open()
            else:
                self.present()

        def request():
            shell_capture(bus, lambda: portal_capture(bus, from_portal))
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(200, request)  # let the window finish hiding before capturing

    def list_windows(self, on_done):
        """The open windows, for the window picker: on_done(windows or None, error)."""
        list_windows(self.get_dbus_connection(), on_done)

    def attach_window(self, value):
        """Attach a capture of the window with this id (as text), or of the whole screen
        ('')."""
        composer = self.window.composer

        def done(result, error):
            if error:
                self.window.show_message(f'No se pudo capturar: {error}')
                return
            path, source = result
            composer.add_attachment(path, source)
            composer.focus()

        bus = self.get_dbus_connection()
        if value:
            capture_window(bus, int(value), done)
        else:
            capture_screen(bus, done)

    def quit_all(self):
        self.window.remember_size()
        self.window.controller.shutdown()
        self.quit()


def main(argv=None):
    # GNOME_AI_LENS_DEBUG=1 shows details (Claude Code processes, unexpected lines).
    logging.basicConfig(format='gnome-ai-lens: %(levelname)s %(name)s: %(message)s',
                        level=logging.DEBUG if os.environ.get('GNOME_AI_LENS_DEBUG') else logging.INFO)
    return LensApp().run(argv if argv is not None else sys.argv)
