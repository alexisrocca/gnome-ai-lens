"""The agent's task list (Claude Code's TodoWrite, Codex's plan) as a checklist."""

from gi.repository import GLib, Gtk, Pango

from ...claude.tools import todo_items

STATE_ICONS = {'completed': 'object-select-symbolic', 'in_progress': 'media-record-symbolic',
               'pending': 'radio-symbolic'}


class TaskList(Gtk.Box):
    """A checklist with its progress. A newer list in the chat folds the older ones."""

    def __init__(self, data):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=['card', 'task-list'])
        self.finished = True
        self.items = todo_items(data)
        done = sum(state == 'completed' for _text, state in self.items)
        self._chevron = Gtk.Image(icon_name='pan-down-symbolic', css_classes=['chevron'])
        line = Gtk.Box(spacing=8)
        line.append(Gtk.Image(icon_name='view-list-bullet-symbolic', css_classes=['dim-label']))
        line.append(Gtk.Label(label='Tareas', xalign=0, hexpand=True, css_classes=['step-title']))
        line.append(Gtk.Label(label=f'{done} de {len(self.items)}',
                              css_classes=['caption', 'dim-label', 'numeric']))
        line.append(self._chevron)
        header = Gtk.Button(child=line, css_classes=['flat', 'step-header', 'task-header'])
        header.connect('clicked', lambda b: self.set_expanded(not self.expanded))
        self.append(header)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=['task-rows'])
        for text, state in self.items:
            row = Gtk.Box(spacing=8, css_classes=[f'task-{state.replace("_", "-")}'])
            row.append(Gtk.Image(icon_name=STATE_ICONS[state], valign=Gtk.Align.START,
                                 css_classes=['task-icon']))
            label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, hexpand=True)
            escaped = GLib.markup_escape_text(text)
            label.set_markup(f'<s>{escaped}</s>' if state == 'completed' else escaped)
            row.append(label)
            rows.append(row)
        self._revealer = Gtk.Revealer(child=rows, reveal_child=True, transition_duration=150)
        self.append(self._revealer)

    @property
    def expanded(self):
        return self._revealer.get_reveal_child()

    def set_expanded(self, expanded):
        self._revealer.set_reveal_child(expanded)
        self._chevron.set_from_icon_name('pan-down-symbolic' if expanded else 'pan-end-symbolic')

    def done(self, _output, _error, _images=()):
        """Same interface as StepRow: the list is complete as soon as it is written."""
