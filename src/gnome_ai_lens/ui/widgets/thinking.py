"""The agent's reasoning, folded under one line."""

from gi.repository import Adw, GLib, Gtk, Pango

from ...rendering.markdown import text_markup
from ..formatting import duration
from .common import set_markup


class ThinkingBlock(Gtk.Box):
    """While it arrives: a spinner and its latest line. Then one short line, "Razonó
    14 s ›" (or "Razonamiento" if it is not known how long), that opens to the full
    text."""

    def __init__(self, text='', seconds=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=['thinking-block'])
        self.text = text
        self.seconds = seconds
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
        self._header = header = Gtk.Button(child=line, css_classes=['flat', 'step-header'])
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

    def finish(self, seconds=None):
        self.finished = True
        if seconds is not None:
            self.seconds = seconds
        if self._pending:
            GLib.source_remove(self._pending)
        self._update()

    def _update(self):
        self._pending = 0
        lines = [line.strip(' *#') for line in self.text.strip().splitlines() if line.strip(' *#')]
        self._state.set_visible_child_name('done' if self.finished else 'running')
        if not self.finished:
            title = 'Razonando'
        elif self.seconds is not None:
            title = f'Razonó {duration(max(self.seconds, 1))}'
        else:
            title = 'Razonamiento'
        self._title.set_label(title)
        # Done, it folds to its title: the line it began with goes to the tooltip.
        self._preview.set_label(lines[-1] if lines and not self.finished else '')
        self._preview.set_visible(not self.finished)
        self._header.set_halign(Gtk.Align.START if self.finished else Gtk.Align.FILL)
        self._header.set_tooltip_text(lines[0] if lines and self.finished
                                      else 'Lo que el asistente fue pensando')
        if self.finished:
            self.add_css_class('thought')
        if self.expanded or self.finished:
            set_markup(self._body, text_markup(self.text.strip()))
        return GLib.SOURCE_REMOVE
