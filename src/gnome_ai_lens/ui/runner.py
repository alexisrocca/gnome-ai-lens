"""The launcher: just the composer, in the middle of the screen (the chat shortcut).

Writing there and pressing Enter opens the chat with the reply. If a conversation
was open or closed a short while ago, it offers to continue it; otherwise the
message starts a new one. GNOME Shell (the extension) centers the window, which a
Wayland app cannot do by itself: it finds it by its title, RUNNER_TITLE.
"""

import time

from gi.repository import Adw, Gtk, Pango

from .composer import Composer
from .window_picker import WindowPicker

RUNNER_TITLE = 'GNOME AI Lens · Lanzador'  # the extension looks for this title
RUNNER_WIDTH = 640
RECENT = 30 * 60  # seconds after closing the chat during which it is offered


class Runner(Adw.Window):
    def __init__(self, app, chat):
        # As tall as its content: Adw.Window would otherwise be at least 200 px tall.
        super().__init__(application=app, title=RUNNER_TITLE, resizable=False,
                         hide_on_close=True, default_width=RUNNER_WIDTH,
                         width_request=RUNNER_WIDTH, height_request=1)
        self.add_css_class('runner')
        self.app, self.chat = app, chat
        self.picker = WindowPicker()
        self.picker.connect('refresh', lambda p: app.list_windows(self._on_windows))
        self.picker.connect('picked', lambda p, value: app.attach_window(value, self.composer))
        self.composer = Composer(self.picker)
        self.composer.set_margin_top(0)
        self.composer.set_margin_bottom(12)
        self.composer.connect('submit', lambda c, prompt: self._submit(prompt))
        self.composer.sent_messages = chat.sent_messages

        # Where the message goes: the recent conversation or a new one.
        self._continue = Gtk.ToggleButton(active=True, css_classes=['flat', 'runner-target'])
        self._continue_label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=40)
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name='document-open-recent-symbolic'))
        content.append(self._continue_label)
        self._continue.set_child(content)
        self._new = Gtk.ToggleButton(group=self._continue, css_classes=['flat', 'runner-target'],
                                     child=Adw.ButtonContent(icon_name='list-add-symbolic',
                                                             label='Nueva'),
                                     tooltip_text='Empezar una conversación nueva')
        open_chat = Gtk.Button(icon_name='window-maximize-symbolic', hexpand=True,
                               halign=Gtk.Align.END, tooltip_text='Abrir el chat',
                               css_classes=['flat', 'circular'])
        open_chat.connect('clicked', lambda b: self.open_chat())
        targets = Gtk.Box(spacing=4, margin_start=12, margin_end=12, margin_top=10)
        for widget in (self._continue, self._new, open_chat):
            targets.append(widget)
        self._targets = Gtk.Revealer(child=targets, transition_duration=0)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(self._targets)
        box.append(self.composer)
        self.set_content(box)

        shortcuts = Gtk.ShortcutController()
        shortcuts.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string('Escape'),
                                                Gtk.CallbackAction.new(lambda *a: self.close() or True)))
        self.add_controller(shortcuts)

    @property
    def recent(self):
        """The conversation to offer continuing: open, or closed a short while ago."""
        conversation = self.chat.conversation
        if not conversation.items:
            return None
        if self.chat.get_visible() or time.monotonic() - self.chat.hidden_at < RECENT:
            return conversation
        return None

    @property
    def continues(self):
        """Whether the message goes to the recent conversation."""
        return self._targets.get_reveal_child() and self._continue.get_active()

    def open(self):
        """Show it, offering the recent conversation if there is one."""
        recent = self.recent
        if recent is not None:
            title = recent.title or 'la conversación anterior'
            self._continue_label.set_label(f'Seguir en «{title}»')
            self._continue.set_tooltip_text('Enviar el mensaje a esta conversación')
            self._continue.set_active(True)
        self._targets.set_reveal_child(recent is not None)
        self.present()
        self.composer.focus()

    def add_attachment(self, path, source=''):
        self.composer.add_attachment(path, source)

    def open_chat(self):
        """Leave the launcher for the chat, taking along what was written."""
        taken = self.composer.take()
        self.close()
        if taken:
            text, attachments = taken
            for path, source in attachments:
                self.chat.add_attachment(path, source)
            if text:
                self.chat.composer.set_text(text)
        self.app.present()

    def _submit(self, prompt):
        taken = self.composer.take(prompt)
        if not taken:
            return
        self.close()
        if not self.continues and self.chat.conversation.items:
            self.chat.new_conversation()
        self.chat.send_message(*taken)
        self.app.present()

    def _on_windows(self, windows, error):
        if error:
            self.picker.set_error(error)
        else:
            self.picker.set_windows(windows)
