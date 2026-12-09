"""Piezas del chat: burbujas, bloques de código, herramientas, permisos y adjuntos."""

import math
import os
import re

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Graphene, Gtk, Pango

from ..latex import render_png, split_lines, to_markup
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


class MathImage(Gtk.Widget):
    """Un PNG dibujado a la escala de la pantalla: mide píxeles / escala, así se ve nítido."""

    def __init__(self, png, width, height, scale):
        super().__init__(halign=Gtk.Align.CENTER)
        self._texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(png))
        self._size = (math.ceil(width / scale), math.ceil(height / scale))

    def do_measure(self, orientation, _for_size):
        size = self._size[0 if orientation == Gtk.Orientation.HORIZONTAL else 1]
        return size, size, -1, -1

    def do_snapshot(self, snapshot):
        snapshot.append_texture(self._texture, Graphene.Rect().init(0, 0, *self._size))


class MathBlock(Gtk.Overlay):
    """Fórmula LaTeX en bloque, dibujada con el color del texto; se vuelve a dibujar si
    cambia el tema o la escala. Si no se puede dibujar, se muestra como texto."""

    def __init__(self, latex):
        super().__init__(css_classes=['math-block'], tooltip_text=latex)
        self.latex = latex
        self._lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                              halign=Gtk.Align.CENTER)
        self.set_child(Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                          hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                          propagate_natural_height=True, child=self._lines))
        copy = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copiar LaTeX',
                          halign=Gtk.Align.END, valign=Gtk.Align.START,
                          css_classes=['flat', 'circular', 'reveal'])
        copy.connect('clicked', lambda b: copy_to_clipboard(b, latex))
        self.add_overlay(copy)
        self._theme_handler = 0
        self.connect('realize', self._on_realize)
        self.connect('unrealize', self._on_unrealize)
        self.connect('notify::scale-factor', lambda *a: self.get_realized() and self._render())

    @property
    def rendered(self):
        """True si se dibujó como imagen (False: como texto)."""
        child = self._lines.get_first_child()
        return isinstance(child, MathImage)

    def _on_realize(self, _widget):
        style = Adw.StyleManager.get_default()
        # En idle: cuando llega la señal, los colores del tema todavía no se recalcularon.
        self._theme_handler = style.connect('notify::dark', lambda *a: GLib.idle_add(self._render))
        self._render()

    def _on_unrealize(self, _widget):
        if self._theme_handler:
            Adw.StyleManager.get_default().disconnect(self._theme_handler)
            self._theme_handler = 0

    def _render(self):
        while child := self._lines.get_first_child():
            self._lines.remove(child)
        rgba = self.get_color()
        color = '#{:02x}{:02x}{:02x}'.format(*(round(c * 255) for c in (rgba.red, rgba.green, rgba.blue)))
        scale = self.get_scale_factor()
        images = []
        for line in split_lines(self.latex):
            rendered = render_png(line, color, scale)
            if rendered is None:
                images = None
                break
            images.append(MathImage(*rendered, scale))
        if images:
            for image in images:
                self._lines.append(image)
        else:
            label = markup_label(to_markup(self.latex, display=True), 'math-text')
            label.set_justify(Gtk.Justification.CENTER)
            self._lines.append(label)
        return GLib.SOURCE_REMOVE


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
    """Respuesta de Claude en Markdown. Mientras llega, se redibuja cada 60 ms como mucho."""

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
        self.running = True
        self._output = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.CHAR,
                                 selectable=True, focusable=False,
                                 css_classes=['monospace', 'dim-label', 'tool-output'])
        self.set_child(self._output)

    def done(self, output, error):
        self.running = False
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
    """Captura adjunta, todavía sin enviar: miniatura, de dónde es y un botón para quitarla."""

    def __init__(self, path, source, on_remove):
        super().__init__(spacing=8, css_classes=['attachment'])
        self.path, self.source = path, source
        self.append(thumbnail(path, 72, 48))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        texts.append(Gtk.Label(label='Captura', xalign=0, css_classes=['caption-heading']))
        texts.append(Gtk.Label(label=source or os.path.basename(path), xalign=0,
                               ellipsize=Pango.EllipsizeMode.END, max_width_chars=22,
                               css_classes=['caption', 'dim-label']))
        self.append(texts)
        remove = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Quitar',
                            valign=Gtk.Align.CENTER, css_classes=['flat', 'circular'])
        remove.connect('clicked', lambda b: on_remove(self))
        self.append(remove)
