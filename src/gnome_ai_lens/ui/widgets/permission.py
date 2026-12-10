"""Permission request from the agent (Claude Code or Codex)."""

from gi.repository import Adw, GLib, Gtk

from ...claude.tools import tool_detail, tool_diff
from .common import code_block, diff_block, markup_label


class PermissionCard(Gtk.Box):
    """Permission request with Allow / Always allow / Deny.

    on_answer(allow, rules) receives the user's decision (rules: the rules suggested
    by the agent for "Always allow", or None). Without on_answer it is read-only:
    a card from the history, shown already closed with close(verdict).
    """

    def __init__(self, request, on_answer=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                         css_classes=['card', 'permission'])
        self.request = request
        self._on_answer = on_answer
        name = request.get('display_name') or request.get('tool_name', '?')
        data = request.get('input') or {}

        who = GLib.markup_escape_text(request.get('assistant') or 'Claude')
        self.append(markup_label(f'{who} quiere usar <b>{GLib.markup_escape_text(name)}</b>'))
        why = request.get('description') or data.get('description')
        if why:
            self.append(markup_label(GLib.markup_escape_text(why), 'dim-label'))
        tool = request.get('tool_name', '')
        diff = tool_diff(tool, data)
        self.append(diff_block(diff) if diff else
                    code_block(tool_detail(tool, data), 'sh' if tool == 'Bash' else '',
                               None if tool == 'Bash' else 'Detalle'))

        # The buttons go on more lines in narrow windows, aligned to the right.
        self._buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        row = Adw.WrapBox(child_spacing=8, line_spacing=8, align=1.0)
        self.deny_button = Gtk.Button(label='Denegar', css_classes=['destructive-action'])
        self.deny_button.connect('clicked', lambda b: self.deny())
        row.append(self.deny_button)
        rules = request.get('permission_suggestions') or []
        if rules:
            always = Gtk.Button(label='Permitir siempre',
                                tooltip_text='Permitir esto sin preguntar durante esta conversación')
            always.connect('clicked', lambda b: self._answer(True, rules))
            row.append(always)
        self.allow_button = Gtk.Button(label='Permitir', css_classes=['suggested-action'])
        self.allow_button.connect('clicked', lambda b: self.allow())
        row.append(self.allow_button)
        self._buttons.append(row)
        if on_answer:
            self._buttons.append(Gtk.Label(label='Enter permite · Esc deniega', xalign=1,
                                           wrap=True, css_classes=['caption', 'dim-label']))
        self.append(self._buttons)

    @property
    def pending(self):
        return self._buttons.get_parent() is not None

    def allow(self):
        self._answer(True)

    def deny(self):
        self._answer(False)

    def _answer(self, allow, rules=None):
        self.close('Permitido' if allow else 'Denegado')
        if self._on_answer:
            self._on_answer(allow, rules)

    def close(self, verdict):
        """Stop waiting for an answer and show the verdict. Safe to call more than once."""
        if not self.pending:
            return
        self.remove(self._buttons)
        self.append(Gtk.Label(label=verdict, xalign=1, css_classes=['dim-label']))
        self.add_css_class('answered')
