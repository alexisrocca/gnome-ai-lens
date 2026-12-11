"""Chat messages: what the user sent, the agent's Markdown reply and notices."""

from gi.repository import Adw, GLib, Gtk, Pango

from ...rendering.markdown import markdown_blocks, text_markup
from ..formatting import clock, duration, when
from .common import code_block, copy_to_clipboard, markup_label, open_file, set_markup
from .formula import MathBlock
from .media import ChartBlock, ImageBlock, scaled_thumbnail
from .table import TableBlock


def _action_button(icon, label, tooltip):
    return Gtk.Button(child=Adw.ButtonContent(icon_name=icon, label=label),
                      tooltip_text=tooltip, css_classes=['flat', 'message-action'])


def _copy_button(get_text, tooltip, icon_only=False):
    """'Copiar' button that confirms with 'Copiado' (or a check) for a moment."""
    if icon_only:
        button = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text=tooltip,
                            css_classes=['flat', 'circular', 'message-action'])
    else:
        button = _action_button('edit-copy-symbolic', 'Copiar', tooltip)

    def show(icon, label):
        if icon_only:
            button.set_icon_name(icon)
        else:
            button.get_child().set_icon_name(icon)
            button.get_child().set_label(label)

    def copied(_button):
        copy_to_clipboard(button, get_text())
        show('object-select-symbolic', 'Copiado')

        def restore():
            show('edit-copy-symbolic', 'Copiar')
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(1500, restore)

    button.connect('clicked', copied)
    return button


def _icon_button(icon, tooltip, **properties):
    return Gtk.Button(icon_name=icon, tooltip_text=tooltip,
                      css_classes=['flat', 'circular', 'message-action'], **properties)


class UserMessage(Gtk.Box):
    """The user's bubble, with its captures; under it, the time it was sent, and copy
    and edit on hover."""

    def __init__(self, text, shots, files=(), sent=None):
        """shots: [(path, source)]; files: [(path, name)] attached files that are not
        images; sent: when it was sent (epoch seconds), if known."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2, halign=Gtk.Align.END,
                         margin_start=40, css_classes=['user-message'])
        self.text = text
        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.END,
                         css_classes=['user-bubble'])
        for path, source in shots:
            button = Gtk.Button(child=scaled_thumbnail(path, 280, 160), tooltip_text='Abrir la captura',
                                halign=Gtk.Align.END, css_classes=['flat', 'thumb-button'])
            button.connect('clicked', lambda b, p=path: open_file(b, p))
            bubble.append(button)
            if source:
                bubble.append(Gtk.Label(label=source, xalign=1, ellipsize=Pango.EllipsizeMode.END,
                                        max_width_chars=40, css_classes=['caption', 'dim-label']))
        for path, name in files:
            chip = Gtk.Button(child=Adw.ButtonContent(icon_name='text-x-generic-symbolic', label=name,
                                                      can_shrink=True),
                              tooltip_text=f'Abrir {path}', halign=Gtk.Align.END,
                              css_classes=['flat', 'file-chip'])
            chip.connect('clicked', lambda b, p=path: open_file(b, p))
            bubble.append(chip)
        if text:
            bubble.append(markup_label(GLib.markup_escape_text(text), 'message-text'))
        self.append(bubble)
        footer = Gtk.Box(halign=Gtk.Align.END, spacing=2, css_classes=['user-footer'])
        if text:
            actions = Gtk.Box(css_classes=['message-actions'])
            actions.append(_copy_button(lambda: self.text, 'Copiar el mensaje', icon_only=True))
            actions.append(_icon_button('document-edit-symbolic',
                                        'Editar: volver a escribirlo en el cuadro de texto',
                                        action_name='win.edit-message',
                                        action_target=GLib.Variant('s', text)))
            footer.append(actions)
        if sent:
            footer.append(Gtk.Label(label=clock(sent), tooltip_text=when(sent), margin_end=6,
                                    css_classes=['caption', 'message-meta']))
        if footer.get_first_child():
            self.append(footer)


class AssistantMessage(Gtk.Box):
    """The agent's reply in Markdown. While it arrives it is redrawn at most every 60 ms,
    and only from the first block that changed, so formulas and code already shown stay.
    Once complete it gets a footer: copy, answer again (the latest reply only) and which
    model answered and how long it took."""

    def __init__(self, text='', meta=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2,
                         css_classes=['assistant-message'])
        self.text = text
        self.meta = meta or {}
        self._pending = 0
        self._blocks = []  # [(kind, body, widget)] currently shown
        self._regenerate = None
        self._content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.append(self._content)

    def append_text(self, chunk):
        self.text += chunk
        if not self._pending:
            self._pending = GLib.timeout_add(60, self._render)

    @staticmethod
    def _widget(kind, body):
        if kind == 'code':
            return code_block(body, getattr(body, 'language', ''))
        if kind == 'table':
            return TableBlock(body)
        if kind == 'math':
            return MathBlock(body)
        if kind == 'chart':
            return ChartBlock(body)
        if kind == 'chart-pending':
            pending = Gtk.Box(spacing=8, css_classes=['dim-label'])
            pending.append(Adw.Spinner())
            pending.append(Gtk.Label(label='Dibujando el gráfico…'))
            return pending
        if kind == 'image':
            return ImageBlock(*body)
        return markup_label(text_markup(body), 'message-text')

    def _render(self):
        self._pending = 0
        blocks = markdown_blocks(self.text)
        shown = []
        for index, (kind, body) in enumerate(blocks):
            old = self._blocks[index] if index < len(self._blocks) else None
            if old and old[:2] == (kind, body):
                shown.append(old)
            elif old and old[0] == kind == 'text':  # the paragraph still arriving
                set_markup(old[2], text_markup(body))
                shown.append((kind, body, old[2]))
            else:
                if old:
                    self._content.remove(old[2])
                widget = self._widget(kind, body)
                previous = shown[-1][2] if shown else None
                self._content.insert_child_after(widget, previous)
                shown.append((kind, body, widget))
        for _kind, _body, widget in self._blocks[len(blocks):]:
            self._content.remove(widget)
        self._blocks = shown
        return GLib.SOURCE_REMOVE

    def finish(self, meta=None):
        if self._pending:
            GLib.source_remove(self._pending)
            self._pending = 0
        if meta:
            self.meta = meta
        self._render()
        if not self.text.strip():
            return
        footer = Gtk.Box(spacing=2, css_classes=['message-actions', 'reply-footer'])
        footer.append(_copy_button(lambda: self.text, 'Copiar la respuesta en Markdown',
                                   icon_only=True))
        self._regenerate = _icon_button('view-refresh-symbolic',
                                        'Volver a responder el último mensaje',
                                        action_name='win.retry', visible=False)
        footer.append(self._regenerate)
        details = [self.meta.get('model')]
        if self.meta.get('seconds') is not None:
            details.append(duration(self.meta['seconds']))
        details = [detail for detail in details if detail]
        if details:
            meta = Gtk.Label(label=' · '.join(details), margin_start=6,
                             css_classes=['caption', 'message-meta'])
            if self.meta.get('time'):
                meta.set_tooltip_text(when(self.meta['time']))
            footer.append(meta)
        self.append(footer)

    def set_latest(self, latest):
        """Only the latest reply offers to answer again."""
        if self._regenerate:
            self._regenerate.set_visible(latest)

    @property
    def latest(self):
        return bool(self._regenerate and self._regenerate.get_visible())


class ChatNotice(Gtk.Box):
    """A note from the app (dimmed) or an error (in red), with an icon. Errors offer to
    send the last message again."""

    def __init__(self, text, error=False):
        super().__init__(spacing=10, css_classes=['chat-notice', 'chat-error' if error else 'chat-note'])
        self.append(Gtk.Image(icon_name='dialog-error-symbolic' if error else 'dialog-information-symbolic',
                              valign=Gtk.Align.START, css_classes=['notice-icon']))
        label = markup_label(GLib.markup_escape_text(text))
        label.set_hexpand(True)
        self.append(label)
        if error:
            retry = Gtk.Button(child=Adw.ButtonContent(icon_name='view-refresh-symbolic',
                                                       label='Reintentar'),
                               action_name='win.retry', valign=Gtk.Align.CENTER,
                               tooltip_text='Enviar de nuevo el último mensaje',
                               css_classes=['flat', 'retry-button'])
            self.append(retry)
