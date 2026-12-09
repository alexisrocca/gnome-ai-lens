"""Claude Code tool use in the chat."""

from gi.repository import Adw, Gtk, Pango

from ...claude.tools import tool_detail


class ToolRow(Gtk.Expander):
    """Tool use: spinner while running, then ✓ or ✗ and the collapsed output."""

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
