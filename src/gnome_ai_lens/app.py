"""The application: a single background instance that receives captures on the command line.

    gnome-ai-lens [--image PNG [--source "App — Window"]]
                  [--show|--toggle|--runner|--new|--background]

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
from .ui.preferences import PreferencesDialog
from .ui.runner import Runner
from .ui.window import LensWindow

OPTIONS = [
    ('image', GLib.OptionArg.STRING, 'Adjuntar una captura (PNG)', 'ARCHIVO'),
    ('source', GLib.OptionArg.STRING, 'De qué app o ventana es la captura', 'TEXTO'),
    ('show', GLib.OptionArg.NONE, 'Mostrar el chat', None),
    ('toggle', GLib.OptionArg.NONE, 'Mostrar u ocultar el chat', None),
    ('runner', GLib.OptionArg.NONE, 'Abrir el lanzador (o cerrar el chat si está al frente)', None),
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
        self.runner = None
        self._capture_to_runner = False  # the capture under way was asked from the launcher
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
            if self._capture_to_runner:
                self._capture_to_runner = False
                self.runner.add_attachment(path, opts.get('source', ''))
                self.runner.open()
                return 0
            window.add_attachment(path, opts.get('source', ''))
        if opts.get('runner'):
            self.toggle_runner()
            return 0
        if opts.get('toggle') and window.is_visible() and window.is_active():
            window.set_visible(False)
        elif not opts.get('background') or opts.get('image') or opts.get('show'):
            self.present()
        return 0

    def present(self):
        if self.runner:
            self.runner.close()
        self.window.present()
        self.window.focus_input()

    def toggle_runner(self):
        """The chat shortcut: closes the chat if it is in front, otherwise opens or closes
        the launcher."""
        if self.window.is_visible() and self.window.is_active():
            self.window.set_visible(False)
            return
        if self.runner is None:
            self.runner = Runner(self, self.window)
        if self.runner.is_visible():
            self.runner.close()
        else:
            self.runner.open()

    def show_preferences(self):
        self.present()
        PreferencesDialog(self.window).present(self.window)

    def notify_if_hidden(self, title, body):
        if self.window.is_visible() and self.window.is_active():
            return
        notification = Gio.Notification.new(title)
        notification.set_body(body)
        notification.set_default_action('app.show')
        self.send_notification('gnome-ai-lens', notification)

    def capture(self):
        """Hide the chat (or the launcher) and request a capture (from the extension or,
        if missing, the portal); it is attached where it was asked from."""
        self._capture_to_runner = bool(self.runner and self.runner.is_visible())
        if self.runner:
            self.runner.close()
        self.window.set_visible(False)
        bus = self.get_dbus_connection()

        def from_portal(path):
            if self._capture_to_runner:
                self._capture_to_runner = False
                if path:
                    self.runner.add_attachment(path)
                self.runner.open()
                return
            if path:
                self.window.add_attachment(path)
            self.present()

        def request():
            shell_capture(bus, lambda: portal_capture(bus, from_portal))
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(200, request)  # let the window finish hiding before capturing

    def list_windows(self, on_done):
        """The open windows, for the window picker: on_done(windows or None, error)."""
        list_windows(self.get_dbus_connection(), on_done)

    def attach_window(self, value, composer=None):
        """Attach a capture of the window with this id (as text), or of the whole screen
        (''), to the chat's composer or the given one (the launcher's)."""
        composer = composer or self.window.composer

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
