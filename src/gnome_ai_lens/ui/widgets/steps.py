"""The agent's steps (tool uses) in the chat.

Consecutive steps are shown together in a StepGroup: a single step is shown on
its own; two or more fold into one line ("3 pasos") that shows the step running
and opens to the full list. Each StepRow opens to what it ran and its output.
"""

from gi.repository import Adw, Gtk, Pango

from ...claude.tools import tool_detail, tool_diff, tool_icon, tool_title
from .common import code_block, diff_block, open_file, thumbnail

OUTPUT_LIMIT = 4000
SCROLL_LINES = 12  # output longer than this scrolls inside its box


def _chevron():
    return Gtk.Image(icon_name='pan-end-symbolic', css_classes=['chevron'])


def _set_open(chevron, revealer, opened):
    revealer.set_reveal_child(opened)
    chevron.set_from_icon_name('pan-down-symbolic' if opened else 'pan-end-symbolic')


class StepState(Gtk.Stack):
    """Spinner while running, then the tool's icon (or an error icon)."""

    def __init__(self, icon_name):
        super().__init__(valign=Gtk.Align.CENTER, css_classes=['step-state'])
        self.add_named(Adw.Spinner(), 'running')
        self._icon = Gtk.Image(icon_name=icon_name)
        self.add_named(self._icon, 'done')
        self.set_visible_child_name('running')

    def finish(self, icon_name=None, error=False):
        if icon_name:
            self._icon.set_from_icon_name(icon_name)
        for name in ('error', 'dim-label'):
            self._icon.remove_css_class(name)
        self._icon.add_css_class('error' if error else 'dim-label')
        self.set_visible_child_name('done')

    def restart(self):
        self.set_visible_child_name('running')


class StepRow(Gtk.Box):
    """One tool use: what it does and on what; opens to the full detail and the output."""

    def __init__(self, name, data):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=['step'])
        self.name = name
        self.title = tool_title(name)
        detail = tool_detail(name, data).strip()
        self.summary = detail.split('\n', 1)[0]
        self.finished = False
        self.error = False
        self.on_change = None  # set by the StepGroup

        self._state = StepState(tool_icon(name))
        self._chevron = _chevron()
        line = Gtk.Box(spacing=8)
        line.append(self._state)
        line.append(Gtk.Label(label=self.title, xalign=0, css_classes=['step-title']))
        line.append(Gtk.Label(label=self.summary, xalign=0, hexpand=True,
                              ellipsize=Pango.EllipsizeMode.END,
                              css_classes=['monospace', 'dim-label', 'step-detail']))
        line.append(self._chevron)
        header = Gtk.Button(child=line, tooltip_text=detail[:300] or None,
                            css_classes=['flat', 'step-header'])
        header.connect('clicked', lambda b: self.toggle())
        self.append(header)

        body = self._body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                                    css_classes=['step-body'])
        diff = tool_diff(name, data)
        if diff:
            body.append(diff_block(diff))
        elif '\n' in detail or len(detail) > 60:
            bash = name == 'Bash'
            body.append(code_block(detail, 'sh' if bash else '', None if bash else 'Detalle'))
        # Like a terminal: long lines scroll sideways instead of wrapping.
        self._output = Gtk.Label(xalign=0, yalign=0, selectable=True, focusable=False,
                                 label='Todavía sin resultado.',
                                 css_classes=['monospace', 'step-output'])
        self._output_box = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=240,
                                              vscrollbar_policy=Gtk.PolicyType.NEVER,
                                              child=self._output, css_classes=['step-output-box'])
        body.append(self._output_box)
        self._revealer = Gtk.Revealer(child=body, transition_duration=150)
        self.append(self._revealer)

    @property
    def expanded(self):
        return self._revealer.get_reveal_child()

    def toggle(self):
        _set_open(self._chevron, self._revealer, not self.expanded)

    def done(self, output, error, images=()):
        """The result: its text and, if the tool returned any, its images."""
        self.finished, self.error = True, bool(error)
        for path in images:
            button = Gtk.Button(child=thumbnail(path, 360, 220), tooltip_text='Abrir la imagen',
                                halign=Gtk.Align.START, css_classes=['flat', 'thumb-button'])
            button.connect('clicked', lambda b, p=path: open_file(b, p))
            self._body.append(button)
        self._state.finish(error=self.error)
        output = (output or '').strip() or '(sin salida)'
        if len(output) > OUTPUT_LIMIT:
            output = output[:OUTPUT_LIMIT] + '\n…'
        self._output.set_text(output)
        # A vertical scrollbar makes the box at least ~60 px tall: only for long output.
        if output.count('\n') >= SCROLL_LINES:
            self._output_box.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        if self.error:
            self._output.add_css_class('error')
            self.add_css_class('failed')
        if self.on_change:
            self.on_change()


class StepGroup(Gtk.Box):
    """Consecutive steps. With one it shows just that step; with more, a summary line
    that opens to the list."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=['steps'])
        self.steps: list[StepRow] = []
        self._opened = False

        self._state = StepState('view-list-bullet-symbolic')
        self._title = Gtk.Label(xalign=0, css_classes=['step-title'])
        self._detail = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                                 css_classes=['dim-label', 'step-detail'])
        self._count = Gtk.Label(css_classes=['dim-label', 'caption', 'numeric'])
        self._chevron = _chevron()
        line = Gtk.Box(spacing=8)
        for child in (self._state, self._title, self._detail, self._count, self._chevron):
            line.append(child)
        self._header = Gtk.Button(child=line, visible=False, css_classes=['flat', 'step-header'])
        self._header.connect('clicked', lambda b: self.toggle())
        self.append(self._header)

        self._list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._revealer = Gtk.Revealer(child=self._list, reveal_child=True, transition_duration=150)
        self.append(self._revealer)

    def __len__(self):
        return len(self.steps)

    @property
    def expanded(self):
        return self._revealer.get_reveal_child()

    def add(self, step: StepRow):
        self.steps.append(step)
        step.on_change = self._sync
        self._list.append(step)
        self._sync()

    def toggle(self):
        self._opened = not self._opened
        _set_open(self._chevron, self._revealer, self._opened)

    def _sync(self):
        several = len(self.steps) > 1
        self._header.set_visible(several)
        self._list.set_css_classes(['step-list'] if several else [])
        if not several:
            self._revealer.set_reveal_child(True)
            return
        _set_open(self._chevron, self._revealer, self._opened)
        running = [step for step in self.steps if not step.finished]
        errors = sum(step.error for step in self.steps)
        if running:
            current = running[-1]
            self._state.restart()
            self._title.set_label(current.title)
            self._detail.set_label(current.summary)
            self._detail.add_css_class('monospace')
            self._count.set_label(f'paso {len(self.steps)}')
            return
        self._state.finish('dialog-warning-symbolic' if errors else 'view-list-bullet-symbolic',
                           error=bool(errors))
        self._title.set_label(f'{len(self.steps)} pasos')
        titles = list(dict.fromkeys(step.title for step in self.steps))
        self._detail.set_label(', '.join(titles[:1] + [t.lower() for t in titles[1:]]))
        self._detail.remove_css_class('monospace')
        self._count.set_label(f'{errors} con error' if errors else '')
        self._count.set_visible(bool(errors))
        self._count.set_css_classes(['caption', 'error'] if errors else ['caption', 'dim-label'])
