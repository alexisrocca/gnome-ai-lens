"""Compose area: attached captures, quick actions, text and send/stop."""

from gi.repository import Gdk, GObject, Gtk

from ..claude.prompts import QUICK_ACTIONS
from .widgets import Attachment


class Composer(Gtk.Box):
    """Signals: submit(request) on send (request = '' or a quick action's); stop()."""

    __gsignals__ = {
        'submit': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        'stop': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    PLACEHOLDER = 'Preguntá algo…'
    PLACEHOLDER_SHOT = '¿Qué querés saber de la captura?'

    def __init__(self, window_picker: Gtk.Popover):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12,
                         margin_end=12, margin_bottom=4, margin_top=6)
        self.busy = False

        self._attachments = Gtk.Box(spacing=8)
        self._attach_scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                   propagate_natural_height=True,
                                                   child=self._attachments, visible=False)
        self._quick = Gtk.Box(spacing=6)
        for label, prompt in QUICK_ACTIONS:
            button = Gtk.Button(label=label, css_classes=['pill', 'small-pill'])
            button.connect('clicked', lambda b, p=prompt: self.emit('submit', p))
            self._quick.append(button)
        self._quick_scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                  propagate_natural_height=True,
                                                  child=self._quick, visible=False)

        self._input = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False,
                                   top_margin=6, bottom_margin=6, left_margin=4, right_margin=4)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self._on_key)
        self._input.add_controller(keys)
        self._placeholder = placeholder = Gtk.Label(label=self.PLACEHOLDER, xalign=0, can_target=False,
                                valign=Gtk.Align.START, margin_top=6, margin_start=4,
                                css_classes=['dim-label'])
        self._input.get_buffer().connect(
            'changed', lambda b: placeholder.set_visible(b.get_char_count() == 0))
        # EXTERNAL: scrolls without reserving height for a scrollbar.
        input_scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                            vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                            propagate_natural_height=True,
                                            max_content_height=160, child=self._input)
        input_overlay = Gtk.Overlay(child=input_scroller, hexpand=True, valign=Gtk.Align.CENTER)
        input_overlay.add_overlay(placeholder)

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

        self.append(self._attach_scroller)
        self.append(self._quick_scroller)
        self.append(row)
        self.set_busy(False)

    def focus(self):
        self._input.grab_focus()

    def add_attachment(self, path, source=''):
        self._attachments.append(Attachment(path, source, self._remove_attachment))
        self._sync_attachments()

    def take(self, prompt=''):
        """(text, [(path, source)]) to send, clearing the composer; None if there is nothing."""
        buffer = self._input.get_buffer()
        typed = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()
        text = '\n\n'.join(t for t in (prompt, typed) if t)
        if not text and self._attachments.get_first_child() is None:
            return None
        attachments = []
        while child := self._attachments.get_first_child():
            attachments.append((child.path, child.source))
            self._attachments.remove(child)
        buffer.set_text('')
        self._sync_attachments()
        return text, attachments

    def set_busy(self, busy):
        self.busy = busy
        self._send.set_icon_name('media-playback-stop-symbolic' if busy else 'go-up-symbolic')
        self._send.set_tooltip_text('Detener' if busy else 'Enviar (Enter)')
        self._send.set_css_classes(['circular', 'destructive-action' if busy else 'suggested-action'])

    def _remove_attachment(self, widget):
        self._attachments.remove(widget)
        self._sync_attachments()

    def _sync_attachments(self):
        has = self._attachments.get_first_child() is not None
        self._attach_scroller.set_visible(has)
        self._quick_scroller.set_visible(has)
        self._placeholder.set_label(self.PLACEHOLDER_SHOT if has else self.PLACEHOLDER)

    def _on_key(self, _controller, keyval, _keycode, state):
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state & Gdk.ModifierType.SHIFT_MASK:
            if not self.busy:
                self.emit('submit', '')
            return True
        return False
