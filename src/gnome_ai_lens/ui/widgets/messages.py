"""Chat messages: what the user sent and Claude's Markdown reply."""

from gi.repository import Adw, GLib, Gtk, Pango

from ...rendering.markdown import markdown_blocks, text_markup
from .common import code_block, copy_to_clipboard, markup_label, open_file, thumbnail
from .formula import MathBlock


class UserMessage(Gtk.Box):
    def __init__(self, text, shots):
        """shots: [(path, source)]"""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                         halign=Gtk.Align.END, margin_start=48, css_classes=['user-bubble'])
        for path, source in shots:
            button = Gtk.Button(child=thumbnail(path, 280, 160), tooltip_text='Abrir la captura',
                                css_classes=['flat', 'thumb-button'])
            button.connect('clicked', lambda b, p=path: open_file(b, p))
            self.append(button)
            if source:
                self.append(Gtk.Label(label=source, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                      max_width_chars=40, css_classes=['caption', 'dim-label']))
        if text:
            self.append(markup_label(GLib.markup_escape_text(text)))


class AssistantMessage(Gtk.Box):
    """Claude's reply in Markdown. While it arrives, it is redrawn at most every 60 ms."""

    def __init__(self, text=''):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                         css_classes=['assistant-message'])
        self.text = text
        self._pending = 0
        self._content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.append(self._content)

    def append_text(self, chunk):
        self.text += chunk
        if not self._pending:
            self._pending = GLib.timeout_add(60, self._render)

    def _render(self):
        self._pending = 0
        while child := self._content.get_first_child():
            self._content.remove(child)
        for kind, body in markdown_blocks(self.text):
            if kind == 'code':
                self._content.append(code_block(body))
            elif kind == 'math':
                self._content.append(MathBlock(body))
            else:
                self._content.append(markup_label(text_markup(body)))
        return GLib.SOURCE_REMOVE

    def finish(self):
        if self._pending:
            GLib.source_remove(self._pending)
        self._render()
        if self.text.strip():
            copy = Gtk.Button(child=Adw.ButtonContent(icon_name='edit-copy-symbolic', label='Copiar'),
                              tooltip_text='Copiar la respuesta en Markdown', halign=Gtk.Align.START,
                              css_classes=['flat', 'message-action'])
            copy.connect('clicked', lambda b: self._copied(b))
            self.append(copy)

    def _copied(self, button):
        copy_to_clipboard(button, self.text)
        content = button.get_child()
        content.set_icon_name('object-select-symbolic')
        content.set_label('Copiado')

        def restore():
            content.set_icon_name('edit-copy-symbolic')
            content.set_label('Copiar')
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(1500, restore)
