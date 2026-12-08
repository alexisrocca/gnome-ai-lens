"""Piezas del chat: burbujas, bloques de código, herramientas, permisos y adjuntos."""

import os
import re

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from ..markdown import markdown_blocks, text_markup
from ..tools import tool_detail


def copy_to_clipboard(widget, text):
    widget.get_display().get_clipboard().set(text)


def open_file(widget, path):
    Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(widget.get_root(), None, None)


def markup_label(markup, css=None):
    """Label seleccionable con markup de Pango; si el markup es inválido, va como texto."""
    label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                      selectable=True, focusable=False)
    try:
        # Pango no conoce <a>: eso lo resuelve Gtk.Label.
        Pango.parse_markup(re.sub(r'</?a\b[^>]*>', '', markup), -1, '\u0000')
        label.set_markup(markup)
    except GLib.Error:
        label.set_text(markup)
    if css:
        label.add_css_class(css)
    return label


def code_block(text):
    label = Gtk.Label(label=text, xalign=0, yalign=0, selectable=True, focusable=False,
                      css_classes=['monospace'])
    scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                  hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                  propagate_natural_height=True, child=label)
    copy = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copiar',
                      halign=Gtk.Align.END, valign=Gtk.Align.START,
                      css_classes=['flat', 'circular'])
    copy.connect('clicked', lambda b: copy_to_clipboard(b, text))
    overlay = Gtk.Overlay(child=scroller, css_classes=['code-block'])
    overlay.add_overlay(copy)
    return overlay


def thumbnail(path, width, height):
    """Miniatura que entra en width×height (Gtk.Picture pediría el tamaño real)."""
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, True)
        picture = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
        picture.set_size_request(pixbuf.get_width(), pixbuf.get_height())
    except GLib.Error:
        picture = Gtk.Picture(alternative_text=os.path.basename(str(path)))
        picture.set_size_request(width, height)
    picture.set_content_fit(Gtk.ContentFit.SCALE_DOWN)  # nunca agrandarla
    picture.set_halign(Gtk.Align.START)
    picture.set_valign(Gtk.Align.START)
    picture.add_css_class('thumb')
    return picture


class UserMessage(Gtk.Box):
    def __init__(self, text, shots):
        """shots: [(ruta, origen)]"""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                         halign=Gtk.Align.END, margin_start=48, css_classes=['user-bubble'])
        for path, source in shots:
            button = Gtk.Button(child=thumbnail(path, 280, 160), tooltip_text=source or str(path),
                                css_classes=['flat', 'thumb-button'])
            button.connect('clicked', lambda b, p=path: open_file(b, p))
            self.append(button)
        if text:
            self.append(markup_label(GLib.markup_escape_text(text)))


class AssistantMessage(Gtk.Box):
    """Respuesta de Claude en Markdown. Mientras llega, se redibuja cada 60 ms como mucho."""

    def __init__(self, text=''):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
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
            self._content.append(code_block(body) if kind == 'code'
                                 else markup_label(text_markup(body)))
        return GLib.SOURCE_REMOVE

    def finish(self):
        if self._pending:
            GLib.source_remove(self._pending)
        self._render()
        if self.text.strip():
            copy = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copiar respuesta',
                              halign=Gtk.Align.START, css_classes=['flat', 'dim-label'])
            copy.connect('clicked', lambda b: copy_to_clipboard(b, self.text))
            self.append(copy)


class ToolRow(Gtk.Expander):
    """Uso de una herramienta: spinner mientras corre, después ✓ o ✗ y la salida plegada."""

    def __init__(self, name, data):
        header = Gtk.Box(spacing=8)
        spinner = Adw.Spinner()
        header.append(spinner)
        header.append(Gtk.Label(label=name, css_classes=['heading']))
        summary = tool_detail(name, data).split('\n', 1)[0]
        header.append(Gtk.Label(label=summary, ellipsize=Pango.EllipsizeMode.END,
                                xalign=0, hexpand=True, css_classes=['monospace', 'dim-label']))
        super().__init__(label_widget=header, css_classes=['tool-row'])
        self._state = spinner
        self._output = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.CHAR,
                                 selectable=True, focusable=False,
                                 css_classes=['monospace', 'dim-label', 'tool-output'])
        self.set_child(self._output)

    def done(self, output, error):
        icon = Gtk.Image(icon_name='dialog-error-symbolic' if error else 'object-select-symbolic',
                         css_classes=['error' if error else 'success'])
        box = self._state.get_parent()
        box.insert_child_after(icon, self._state)
        box.remove(self._state)
        self._state = icon
        output = output.strip() or '(sin salida)'
        self._output.set_text(output if len(output) < 4000 else output[:4000] + '\n…')


class PermissionCard(Gtk.Box):
    """Pedido de permiso de Claude Code con Permitir / Permitir siempre / Denegar.

    on_answer(card, allow, rules) recibe la decisión; on_close(veredicto) se llama una vez,
    cuando la tarjeta deja de esperar (respondida, cancelada o sin respuesta).
    """

    def __init__(self, request, on_answer=None, on_close=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                         css_classes=['card', 'permission'])
        self.request = request
        self._on_answer = on_answer
        self._on_close = on_close
        name = request.get('display_name') or request.get('tool_name', '?')
        data = request.get('input') or {}

        self.append(markup_label(f'Claude quiere usar <b>{GLib.markup_escape_text(name)}</b>'))
        why = request.get('description') or data.get('description')
        if why:
            self.append(markup_label(GLib.markup_escape_text(why), 'dim-label'))
        self.append(code_block(tool_detail(request.get('tool_name', ''), data)))

        self._buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.deny_button = Gtk.Button(label='Denegar', css_classes=['destructive-action'])
        self.deny_button.connect('clicked', lambda b: self._answer(False))
        self._buttons.append(self.deny_button)
        rules = request.get('permission_suggestions') or []
        if rules:
            always = Gtk.Button(label='Permitir siempre',
                                tooltip_text='Permitir esto sin preguntar durante esta conversación')
            always.connect('clicked', lambda b: self._answer(True, rules))
            self._buttons.append(always)
        self.allow_button = Gtk.Button(label='Permitir', css_classes=['suggested-action'])
        self.allow_button.connect('clicked', lambda b: self._answer(True))
        self._buttons.append(self.allow_button)
        self.append(self._buttons)

    @property
    def pending(self):
        return self._buttons.get_parent() is not None

    def _answer(self, allow, rules=None):
        if rules:  # solo para esta conversación, no en los settings de Claude Code
            rules = [dict(rule, destination='session') for rule in rules]
        if self._on_answer:
            self._on_answer(self, allow, rules)
        self.close('Permitido' if allow else 'Denegado')

    def close(self, verdict):
        if not self.pending:
            return
        self.remove(self._buttons)
        self.append(Gtk.Label(label=verdict, xalign=1, css_classes=['dim-label']))
        self.add_css_class('answered')
        if self._on_close:
            self._on_close(verdict)


class Attachment(Gtk.Box):
    """Captura adjunta, todavía sin enviar."""

    def __init__(self, path, source, on_remove):
        super().__init__()
        self.path, self.source = path, source
        overlay = Gtk.Overlay(child=thumbnail(path, 120, 64), tooltip_text=source or path)
        remove = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Quitar',
                            halign=Gtk.Align.END, valign=Gtk.Align.START,
                            css_classes=['circular', 'osd'])
        remove.connect('clicked', lambda b: on_remove(self))
        overlay.add_overlay(remove)
        self.append(overlay)
