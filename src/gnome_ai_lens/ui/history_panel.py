"""History sidebar: search, open and delete conversations."""

from gi.repository import Adw, GObject, Gtk, Pango

from ..conversation.providers import provider
from .formatting import clock, date_group


class HistoryRow(Gtk.ListBoxRow):
    def __init__(self, conversation, on_delete):
        super().__init__(css_classes=['history-row'])
        self.conversation = conversation
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        self._title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self._when = Gtk.Label(xalign=0, css_classes=['dim-label', 'caption'])
        texts.append(self._title)
        texts.append(self._when)
        delete = Gtk.Button(icon_name='user-trash-symbolic', tooltip_text='Borrar',
                            valign=Gtk.Align.CENTER, css_classes=['flat', 'circular', 'reveal'])
        delete.connect('clicked', lambda b: on_delete(self.conversation))
        box = Gtk.Box(spacing=6, margin_top=4, margin_bottom=4, margin_start=4)
        box.append(texts)
        box.append(delete)
        self.set_child(box)
        self.refresh()

    def refresh(self):
        self._title.set_label(self.conversation.title or 'Conversación')
        self._title.set_tooltip_text(self.conversation.title)
        agent = provider(self.conversation.provider).name
        self._when.set_label(f'{agent} · {clock(self.conversation.updated)}')

    @property
    def group(self):
        return date_group(self.conversation.updated)


class HistoryPanel(Adw.Bin):
    """Signals: open(conversation); delete(conversation), already confirmed by the user."""

    __gsignals__ = {
        'open': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        'delete': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self):
        super().__init__()
        self._rows = {}  # conversation id -> HistoryRow
        self._query = ''
        self._list = Gtk.ListBox(css_classes=['navigation-sidebar'])
        self._list.set_filter_func(lambda row: row.conversation.matches(self._query))
        self._list.set_header_func(self._header)
        self._list.connect('row-activated', lambda box, row: self.emit('open', row.conversation))
        self._placeholder = Gtk.Label(label='Todavía no hay conversaciones.', wrap=True,
                                      margin_top=24, margin_start=12, margin_end=12,
                                      justify=Gtk.Justification.CENTER, css_classes=['dim-label'])
        self._list.set_placeholder(self._placeholder)
        search = Gtk.SearchEntry(placeholder_text='Buscar', margin_start=8, margin_end=8,
                                 margin_bottom=6)
        search.connect('search-changed', self._on_search)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(search)
        content.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                          child=self._list))
        view = Adw.ToolbarView(content=content)  # ToolbarView is final: it goes inside
        self.header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title='Historial'))
        view.add_top_bar(self.header)
        self.set_child(view)

    def __len__(self):
        return len(self._rows)

    def first_rows(self, count):
        """The first `count` rows shown (with the search filter), top first."""
        rows, row = [], self._list.get_first_child()
        while row and len(rows) < count:
            if isinstance(row, HistoryRow) and row.get_child_visible():
                rows.append(row)
            row = row.get_next_sibling()
        return rows

    def recent(self, count):
        """The latest `count` conversations, newest first (whatever the search shows)."""
        found, row = [], self._list.get_first_child()
        while row and len(found) < count:
            if isinstance(row, HistoryRow):
                found.append(row.conversation)
            row = row.get_next_sibling()
        return found

    @property
    def query(self):
        """What the history search is filtering by ('' for nothing)."""
        return self._query

    def set_conversations(self, conversations):
        self._list.remove_all()
        self._rows.clear()
        for conversation in conversations:
            row = self._rows[conversation.id] = HistoryRow(conversation, self._confirm_delete)
            self._list.append(row)

    def touch(self, conversation):
        """Add it or move it to the top, refreshed and selected."""
        row = self._rows.get(conversation.id)
        if row is None:
            row = self._rows[conversation.id] = HistoryRow(conversation, self._confirm_delete)
        else:
            self._list.remove(row)
        self._list.prepend(row)
        row.refresh()
        self._list.invalidate_headers()
        self._list.select_row(row)

    def select(self, conversation):
        row = self._rows.get(conversation.id)
        if row:
            self._list.select_row(row)

    def unselect(self):
        self._list.unselect_all()

    def remove(self, conversation):
        row = self._rows.pop(conversation.id, None)
        if row:
            self._list.remove(row)

    @staticmethod
    def _header(row, before):
        """A heading over the first conversation of each period (Hoy, Ayer…)."""
        group = row.group
        if before is not None and before.group == group:
            row.set_header(None)
            return
        row.set_header(Gtk.Label(label=group, xalign=0, css_classes=['history-heading']))

    def _on_search(self, entry):
        self._query = entry.get_text().strip().lower()
        self._placeholder.set_label('Nada coincide con la búsqueda.' if self._query
                                    else 'Todavía no hay conversaciones.')
        self._list.invalidate_filter()
        self._list.invalidate_headers()

    def _confirm_delete(self, conversation):
        dialog = Adw.AlertDialog(heading='¿Borrar la conversación?',
                                 body=f'«{conversation.title}» y sus capturas se borran para siempre.')
        dialog.add_response('cancel', 'Cancelar')
        dialog.add_response('delete', 'Borrar')
        dialog.set_response_appearance('delete', Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect('response', lambda d, response: response == 'delete'
                       and self.emit('delete', conversation))
        dialog.present(self)
