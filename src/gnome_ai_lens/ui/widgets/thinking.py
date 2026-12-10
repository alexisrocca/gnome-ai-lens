"""The agent's reasoning, folded under one line."""

from gi.repository import Adw, GLib, Gtk, Pango

from ...rendering.markdown import text_markup
from .common import set_markup


class ThinkingBlock(Gtk.Box):
    """While it arrives: a spinner and its latest line. Then "Razonamiento" with its
    first line; it opens to the full text."""

    def __init__(self, text=''):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=['thinking-block'])
        self.text = text
        self.finished = False
        self._pending = 0
        self._state = Gtk.Stack(valign=Gtk.Align.CENTER, css_classes=['step-state'])
        self._state.add_named(Adw.Spinner(), 'running')
        self._state.add_named(Gtk.Image(icon_name='emoji-objects-symbolic',
                                        css_classes=['dim-label']), 'done')
        self._title = Gtk.Label(label='Razonando', xalign=0, css_classes=['step-title'])
        self._preview = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                                  css_classes=['dim-label', 'step-detail'])
        self._chevron = Gtk.Image(icon_name='pan-end-symbolic', css_classes=['chevron'])
        line = Gtk.Box(spacing=8)
        for child in (self._state, self._title, self._preview, self._chevron):
            line.append(child)
        header = Gtk.Button(child=line, css_classes=['flat', 'step-header'],
                            tooltip_text='Lo que el asistente fue pensando')
        header.connect('clicked', lambda b: self.toggle())
        self.append(header)
        self._body = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                               selectable=True, focusable=False, css_classes=['thinking-text'])
        self._revealer = Gtk.Revealer(child=self._body, transition_duration=150)
        self.append(self._revealer)
        self._update()

    @property
    def expanded(self):
        return self._revealer.get_reveal_child()

    def toggle(self):
        opened = not self.expanded
        self._revealer.set_reveal_child(opened)
        self._chevron.set_from_icon_name('pan-down-symbolic' if opened else 'pan-end-symbolic')
        if opened:
            self._update()

    def append_text(self, chunk):
        self.text += chunk
        if not self._pending:
            self._pending = GLib.timeout_add(120, self._update)

    def finish(self):
        self.finished = True
        if self._pending:
            GLib.source_remove(self._pending)
        self._update()

    def _update(self):
        self._pending = 0
        lines = [line.strip(' *#') for line in self.text.strip().splitlines() if line.strip(' *#')]
        self._state.set_visible_child_name('done' if self.finished else 'running')
        self._title.set_label('Razonamiento' if self.finished else 'Razonando')
        self._preview.set_label((lines[0] if self.finished else lines[-1]) if lines else '')
        if self.expanded or self.finished:
            set_markup(self._body, text_markup(self.text.strip()))
        return GLib.SOURCE_REMOVE
