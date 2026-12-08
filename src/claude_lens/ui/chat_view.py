"""La conversación en pantalla: lista de mensajes con scroll que sigue al final."""

from gi.repository import Adw, GLib, Gtk

from .widgets import AssistantMessage, PermissionCard, ToolRow, UserMessage, markup_label


def widget_for_item(item, media_dir):
    """El widget de un elemento guardado del historial (ver history.py)."""
    kind = item.get('kind')
    if kind == 'user':
        shots = [(media_dir / shot['file'], shot.get('source', ''))
                 for shot in item.get('images') or []]
        return UserMessage(item.get('text', ''), shots)
    if kind == 'assistant':
        message = AssistantMessage(item['text'])
        message.finish()
        return message
    if kind == 'tool':
        row = ToolRow(item['name'], item.get('input') or {})
        if 'output' in item:
            row.done(item['output'], item.get('error'))
        else:
            row.done('(sin resultado)', True)
        return row
    if kind == 'permission':
        card = PermissionCard(item['request'])
        card.close(item.get('verdict') or 'Sin respuesta')
        return card
    if kind == 'error':
        return markup_label(f"<b>Error:</b> {GLib.markup_escape_text(item['text'])}", 'error')
    return Gtk.Label(label=item.get('text', ''), xalign=0, wrap=True, css_classes=['dim-label'])


class ChatView(Gtk.Stack):
    def __init__(self):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self._stick = True
        self._messages = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                                 margin_top=12, margin_bottom=12, margin_start=14, margin_end=14)
        clamp = Adw.Clamp(maximum_size=760, child=self._messages, valign=Gtk.Align.END)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      vexpand=True, child=clamp)
        adj = scroller.get_vadjustment()
        adj.connect('value-changed', self._on_scrolled)
        adj.connect('notify::upper', self._on_grew)

        empty = Adw.StatusPage(
            icon_name='local.arocca.ClaudeLens-symbolic',
            title='Marcá algo en pantalla',
            description='Apretá <b>Super+Shift+A</b> y marcá una zona, o hacé clic en una '
                        'ventana para mandarla entera. También podés escribir directamente.',
            css_classes=['compact'])
        self.add_named(empty, 'empty')
        self.add_named(scroller, 'chat')

    def add(self, widget):
        self._messages.append(widget)
        self.set_visible_child_name('chat')

    def clear(self):
        while child := self._messages.get_first_child():
            self._messages.remove(child)
        self.set_visible_child_name('empty')

    def show_items(self, items, media_dir):
        self.clear()
        for item in items:
            self.add(widget_for_item(item, media_dir))
        self.follow()

    def last(self):
        return self._messages.get_last_child()

    def children(self):
        child = self._messages.get_first_child()
        while child:
            yield child
            child = child.get_next_sibling()

    def follow(self):
        """Volver a seguir el final de la conversación."""
        self._stick = True

    def _on_scrolled(self, adj):
        self._stick = adj.get_value() + adj.get_page_size() >= adj.get_upper() - 40

    def _on_grew(self, adj, _pspec):
        if self._stick:
            GLib.idle_add(lambda: adj.set_value(adj.get_upper() - adj.get_page_size()) or False)
