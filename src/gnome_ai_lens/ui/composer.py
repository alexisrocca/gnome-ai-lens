"""Compose area: attached captures, quick actions, text and send/stop."""

import time
from pathlib import Path

from gi.repository import Gdk, GLib, GObject, Gtk

from ..claude.prompts import QUICK_ACTIONS
from .widgets import Attachment

PASTED_DIR = Path(GLib.get_user_cache_dir()) / 'gnome-ai-lens' / 'pasted'
PASTED_KEEP = 7 * 24 * 3600  # pasted images older than this are removed


def clean_pasted(now=None):
    """Remove old pasted images (they were copied into the history when sent)."""
    now = time.time() if now is None else now
    for path in PASTED_DIR.glob('*.png'):
        try:
            if now - path.stat().st_mtime > PASTED_KEEP:
                path.unlink()
        except OSError:
            pass


class Composer(Gtk.Box):
    """Signals: submit(request) on send (request = '' or a quick action's); stop().

    last_message: callable returning the last text the user sent (for ↑), or None.
    """

    __gsignals__ = {
        'submit': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        'stop': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    PLACEHOLDER = 'Preguntá algo…'
    PLACEHOLDER_SHOT = '¿Qué querés saber de la captura?'
    MAX_HEIGHT = 200      # the text grows up to this height, then scrolls
    MAX_HEIGHT_SHORT = 88  # in short windows

    def __init__(self, window_picker: Gtk.Popover):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12,
                         margin_end=12, margin_bottom=4, margin_top=6)
        self.busy = False
        self.last_message = lambda: None

        self._attachments = Gtk.Box(spacing=8)
        self._attach_scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                   propagate_natural_height=True,
                                                   child=self._attachments, visible=False)
        self._quick = Gtk.Box(spacing=6)
        for label, prompt in QUICK_ACTIONS:
            button = Gtk.Button(label=label, css_classes=['pill', 'small-pill'])
            button.connect('clicked', lambda b, p=prompt: self.busy or self.emit('submit', p))
            self._quick.append(button)
        self._quick_scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                  propagate_natural_height=True,
                                                  child=self._quick, visible=False)

        self._input = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                                   top_margin=7, bottom_margin=7, left_margin=4, right_margin=4)
        self._input.update_property([Gtk.AccessibleProperty.LABEL], ['Mensaje'])
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self._on_key)
        self._input.add_controller(keys)
        self._input.connect('paste-clipboard', self._on_paste)
        self._placeholder = Gtk.Label(label=self.PLACEHOLDER, xalign=0, can_target=False,
                                      valign=Gtk.Align.START, margin_top=7, margin_start=4,
                                      css_classes=['dim-label'])
        self._input.get_buffer().connect('changed', lambda b: self._sync())
        # EXTERNAL: scrolls without reserving height for a scrollbar.
        self.input_scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                                 propagate_natural_height=True,
                                                 max_content_height=self.MAX_HEIGHT,
                                                 child=self._input)
        input_overlay = Gtk.Overlay(child=self.input_scroller, hexpand=True, valign=Gtk.Align.CENTER)
        input_overlay.add_overlay(self._placeholder)

        capture = Gtk.Button(icon_name='find-location-symbolic',
                             tooltip_text='Marcar zona de pantalla', action_name='app.capture',
                             valign=Gtk.Align.END, css_classes=['flat', 'circular'])
        add_window = Gtk.MenuButton(icon_name='focus-windows-symbolic', popover=window_picker,
                                    tooltip_text='Agregar una ventana o la pantalla como contexto',
                                    valign=Gtk.Align.END, css_classes=['flat', 'circular'])
        self._send = Gtk.Button(valign=Gtk.Align.END, css_classes=['circular'])
        self._send.connect('clicked',
                           lambda b: self.emit('stop') if self.busy else self.emit('submit', ''))

        row = Gtk.Box(spacing=6, css_classes=['composer'])
        row.append(capture)
        row.append(add_window)
        row.append(input_overlay)
        row.append(self._send)
        click = Gtk.GestureClick()  # the padding around the text also focuses it
        click.connect('released', lambda *a: self.focus())
        row.add_controller(click)

        self.append(self._attach_scroller)
        self.append(self._quick_scroller)
        self.append(row)
        self.set_busy(False)

    @property
    def text(self):
        buffer = self._input.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    def set_text(self, text):
        buffer = self._input.get_buffer()
        buffer.set_text(text)
        buffer.place_cursor(buffer.get_end_iter())
        self.focus()

    @property
    def has_attachments(self):
        return self._attachments.get_first_child() is not None

    def focus(self):
        self._input.grab_focus()

    def add_attachment(self, path, source=''):
        self._attachments.append(Attachment(path, source, self._remove_attachment))
        self._sync()

    def take(self, prompt=''):
        """(text, [(path, source)]) to send, clearing the composer; None if there is nothing."""
        typed = self.text.strip()
        text = '\n\n'.join(t for t in (prompt, typed) if t)
        if not text and not self.has_attachments:
            return None
        attachments = []
        while child := self._attachments.get_first_child():
            attachments.append((child.path, child.source))
            self._attachments.remove(child)
        self._input.get_buffer().set_text('')
        self._sync()
        return text, attachments

    def set_busy(self, busy):
        self.busy = busy
        self._send.set_icon_name('media-playback-stop-symbolic' if busy else 'go-up-symbolic')
        self._send.set_tooltip_text('Detener la respuesta' if busy else 'Enviar (Enter)\n'
                                    'Nueva línea: Mayús+Enter')
        self._send.set_css_classes(['circular', 'send-button',
                                    'destructive-action' if busy else 'suggested-action'])
        self._sync()

    def _remove_attachment(self, widget):
        self._attachments.remove(widget)
        self._sync()

    def _sync(self):
        has = self.has_attachments
        self._attach_scroller.set_visible(has)
        self._quick_scroller.set_visible(has)
        self._placeholder.set_label(self.PLACEHOLDER_SHOT if has else self.PLACEHOLDER)
        empty = self._input.get_buffer().get_char_count() == 0
        self._placeholder.set_visible(empty)
        # Nothing to send: the button is dimmed (stopping is always possible).
        self._send.set_sensitive(self.busy or has or bool(self.text.strip()))

    def _on_key(self, _controller, keyval, _keycode, state):
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state & Gdk.ModifierType.SHIFT_MASK:
            if not self.busy:
                self.emit('submit', '')
            return True
        if keyval == Gdk.KEY_Up and not self.text:
            last = self.last_message()
            if last:
                self.set_text(last)
                return True
        return False

    def _on_paste(self, view):
        """An image on the clipboard (a screenshot, an image copied in the browser) is
        attached instead of pasted as text."""
        clipboard = view.get_clipboard()
        formats = clipboard.get_formats()
        if not formats.contain_gtype(Gdk.Texture.__gtype__):
            return
        GObject.signal_stop_emission_by_name(view, 'paste-clipboard')

        def read(_clipboard, result):
            try:
                texture = clipboard.read_texture_finish(result)
            except GLib.Error:
                return
            if texture is None:
                return
            PASTED_DIR.mkdir(parents=True, exist_ok=True)
            path = PASTED_DIR / f'{time.time_ns()}.png'
            texture.save_to_png(str(path))
            self.add_attachment(str(path), 'Imagen pegada')

        clipboard.read_texture_async(None, read)
