"""The immersive view: the whole chat on the right edge of the screen, over a shade that
darkens towards the edge (the chat shortcut).

It does not copy the chat: the main window lends it its content (history, search,
menu, composer and status bar) while the view is open, so everything works the
same. Each part of the conversation, and of the history, is shown as a bubble.

GNOME Shell (the extension) docks the window to the right edge at the height of the
screen, which a Wayland app cannot do by itself, and slides it in from beyond the
edge and back out (it finds it by its title, IMMERSIVE_TITLE). Here the bubbles pop
in over the slide, from the latest one up (CSS, style.css). The window cannot be
dragged.
"""

import time

from gi.repository import Adw, GLib, Gtk

IMMERSIVE_TITLE = 'GNOME AI Lens · Vista inmersiva'  # the extension looks for this title
VIEW_WIDTH = 760       # the window, shade included (the extension sets it: 880 on wide screens)
CONTENT_WIDTH = 480    # the chat, against the right edge…
WIDE_VIEW = 860        # …and from this window width on (wide screens),
WIDE_CONTENT = 560     # this wide
RECENT = 30 * 60       # seconds after closing the chat during which it is continued
POPS = 6               # bubbles that pop in, one after the other
POP = 320              # ms of a bubble's pop (style.css: immersive-pop)
POP_START, POP_STEP = 180, 45  # ms before the first bubble and between bubbles (pop-N)


def pop_in(widgets, window, now=False):
    """Pop these widgets in, one after the other, the first one first (style.css: .pop,
    .pop-N): once the window has slid in for the most part (POP_START), or now. The
    classes go once the animations are over, counted from when the window is drawn."""
    widgets = list(widgets)[:POPS]
    classes = ['pop', 'pop-now'] if now else ['pop']
    start = 0 if now else POP_START
    for index, widget in enumerate(widgets):
        for name in (*classes, f'pop-{index}'):
            widget.add_css_class(name)

    def done():
        for index, widget in enumerate(widgets):
            for name in (*classes, f'pop-{index}'):
                widget.remove_css_class(name)
        return GLib.SOURCE_REMOVE

    def drawn(*_args):
        GLib.timeout_add(start + POP_STEP * POPS + POP + 60, done)

    if window.get_mapped():
        drawn()
    else:
        handler = window.connect('map', lambda w: w.disconnect(handler) or drawn())


def drags_window(widget):
    """Whether a press on this widget would move the window: it is in a header bar
    (a Gtk.WindowHandle) and not on a button or a text field."""
    while widget is not None:
        if isinstance(widget, (Gtk.Button, Gtk.MenuButton, Gtk.Editable)):
            return False
        if isinstance(widget, Gtk.WindowHandle):
            return True
        widget = widget.get_parent()
    return False


class ImmersiveView(Adw.Window):
    def __init__(self, app, chat):
        # The extension sets the height (and the place).
        super().__init__(application=app, title=IMMERSIVE_TITLE, hide_on_close=True,
                         default_width=VIEW_WIDTH, default_height=720,
                         width_request=CONTENT_WIDTH, height_request=1)
        self.add_css_class('immersive')
        self.chat = chat
        # The chat's own actions (retry, search, export…) work from its content here.
        self.insert_action_group('win', chat)

        self._shade = Gtk.Box(css_classes=['immersive-shade'], hexpand=True, vexpand=True)
        # A click on the shade, outside the chat, closes the view.
        click = Gtk.GestureClick()
        click.connect('released', lambda *a: self.close())
        self._shade.add_controller(click)
        self._slot = Adw.Bin(width_request=CONTENT_WIDTH, halign=Gtk.Align.END,
                             css_classes=['immersive-content'])
        # Not a window that moves: presses on the header bars do not drag it (nor
        # maximize it with a double click).
        pin = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pin.connect('pressed', self._on_press)
        self._slot.add_controller(pin)
        overlay = Gtk.Overlay(child=self._shade)
        overlay.add_overlay(self._slot)
        self.set_content(overlay)
        # Wider on wide screens, where the extension makes the window wider too.
        wide = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f'min-width: {WIDE_VIEW}px'))
        wide.add_setter(self._slot, 'width-request', WIDE_CONTENT)
        self.add_breakpoint(wide)
        chat.add_window_controllers(self)
        chat.connect_history_shown(self._on_history)
        chat.connect_conversation_shown(self._on_conversation)
        self.connect('notify::visible', lambda w, _p: w.get_visible() or w._on_hidden())

    @property
    def recent(self):
        """Whether the current conversation is continued: it is open, or the chat was
        closed a short while ago. Otherwise the view opens with a new one."""
        chat = self.chat
        return chat.get_visible() or time.monotonic() - chat.hidden_at < RECENT

    def open(self):
        if self.get_visible():
            self.present()
            return
        chat = self.chat
        if chat.conversation.items and not self.recent:
            chat.new_conversation()
        chat.set_visible(False)
        chat.lend_content(self._slot)
        pop_in(chat.bubbles(POPS), self)  # before the first frame: they start out of sight
        self.present()
        chat.focus_input()

    def _on_history(self):
        if self.get_mapped() and self.chat.history_shown:
            pop_in(self.chat.history_panel.first_rows(POPS), self, now=True)

    def _on_conversation(self):
        """Another conversation (or none) replaced the one shown: its bubbles pop in."""
        if self.get_mapped():
            pop_in(self.chat.bubbles(POPS), self, now=True)

    def _on_press(self, gesture, _n, x, y):
        if drags_window(self._slot.pick(x, y, Gtk.PickFlags.DEFAULT)):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _on_hidden(self):
        if self.chat.chat.get_root() is self:
            self.chat.take_content_back()
            self.chat.hidden_at = time.monotonic()
