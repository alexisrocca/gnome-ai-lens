"""The immersive view: the whole chat on the right edge of the screen, over a shade that
darkens towards the edge (the chat shortcut).

It does not copy the chat: the main window lends it its content (history, search,
menu, composer and status bar) while the view is open, so everything works the
same. Each part of the conversation, and of the history, is shown as a bubble.

GNOME Shell (the extension) docks the window to the right edge at the height of the
screen, which a Wayland app cannot do by itself, and slides it in from beyond the
edge and back out (it finds it by its title, IMMERSIVE_TITLE). Here the bubbles pop
in over the slide, from the latest one up, and the shade (in its look of that name)
fades in where it is, instead of sliding in with the chat (CSS, style.css). The window cannot be dragged.
"""

import time

from gi.repository import Adw, GLib, GObject, Gtk

IMMERSIVE_TITLE = 'GNOME AI Lens · Vista inmersiva'  # the extension looks for this title
# The extension sets the window's width from the screen's (logical) width; the chat,
# against the right edge, follows the window's: CONTENT_WIDTH, or on small screens
# (a window up to SMALL_VIEW wide) SMALL_CONTENT, or on wide ones (from WIDE_VIEW on)
# WIDE_CONTENT. As extension/…/immersive.js.
VIEW_WIDTH = 800
CONTENT_WIDTH = 480
SMALL_VIEW, SMALL_CONTENT = 700, 400
WIDE_VIEW, WIDE_CONTENT = 900, 560
STYLES = ('frosted', 'shade')  # config 'immersive_style'; CSS classes of the window
RECENT = 30 * 60       # seconds after closing the chat during which it is continued
POPS = 6               # bubbles that pop in, one after the other
POP = 320              # ms of a bubble's pop (style.css: immersive-pop)
POP_START, POP_STEP = 180, 45  # ms before the first bubble and between bubbles (pop-N)
SHADE_IN = 220          # ms until the shade has faded in (style.css: .shade-in)


def after_drawn(window, delay, callback):
    """Call back `delay` ms after the window is drawn (now, if it is already)."""
    def drawn(*_args):
        GLib.timeout_add(delay, lambda: callback() or GLib.SOURCE_REMOVE)

    if window.get_mapped():
        drawn()
    else:
        handler = window.connect('map', lambda w: w.disconnect(handler) or drawn())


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

    after_drawn(window, start + POP_STEP * POPS + POP + 60, done)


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
                         width_request=SMALL_CONTENT, height_request=1)
        self.add_css_class('immersive')
        self.chat = chat
        # The chat's own actions (retry, search, export…) work from its content here.
        self.insert_action_group('win', chat)

        # The shade: it darkens gradually up to the chat, and evenly under it (one
        # layer: two side by side would show a seam between them at fractional
        # scales). In the frosted look, a panel under the chat instead.
        self._shade = Gtk.Box(css_classes=['immersive-backdrop'], hexpand=True, vexpand=True)
        self._shade.append(Gtk.Box(hexpand=True))
        floor = Gtk.Box(css_classes=['immersive-floor'])
        self._shade.append(floor)
        # A click on the shade, outside the chat, closes the view.
        click = Gtk.GestureClick()
        click.connect('released', lambda *a: self.close())
        self._shade.add_controller(click)
        self._slot = Adw.Bin(css_classes=['immersive-content'])
        # Not a window that moves: presses on the header bars, the chat's or a
        # dialog's shown over it (Preferences…), do not drag it (nor maximize it with
        # a double click).
        pin = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pin.connect('pressed', self._on_press)
        self.add_controller(pin)
        # Exactly this wide: not a minimum, which wide content (a capture, a formula)
        # would stretch.
        column = Adw.Clamp(child=self._slot, halign=Gtk.Align.END)
        overlay = Gtk.Overlay(child=self._shade)
        overlay.add_overlay(column)
        self.set_content(overlay)
        self._fit(column, floor, overlay, CONTENT_WIDTH)
        for condition, width in ((f'max-width: {SMALL_VIEW}px', SMALL_CONTENT),
                                 (f'min-width: {WIDE_VIEW}px', WIDE_CONTENT)):
            breakpoint = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(condition))
            self._fit(column, floor, overlay, width, breakpoint)
            self.add_breakpoint(breakpoint)
        chat.add_window_controllers(self)
        chat.connect_history_shown(self._on_history)
        chat.connect_conversation_shown(self._on_conversation)
        chat.connect_appearance_changed(self.apply_style)
        self.apply_style()
        self.connect('notify::visible', lambda w, _p: w.get_visible() or w._on_hidden())

    @staticmethod
    def _fit(column, floor, overlay, width, breakpoint=None):
        """Make the column, and the panel or the shade under it, `width` wide (when the
        breakpoint applies, if one is given). The shade learns it from a class of the
        overlay (style.css: .under-N)."""
        setters = [(column, name, width) for name in
                   ('width-request', 'maximum-size', 'tightening-threshold')]
        for widget, name, value in [*setters, (floor, 'width-request', width),
                                    (overlay, 'css-classes', [f'under-{width}'])]:
            if breakpoint:
                if isinstance(value, list):  # not guessed from a Python list
                    value = GObject.Value(GObject.TYPE_STRV, value)
                breakpoint.add_setter(widget, name, value)
            else:
                widget.set_property(name, value)

    def apply_style(self):
        """The look chosen in Preferences (style.css: window.immersive.frosted/.shade)."""
        style = self.chat.config.get('immersive_style')
        style = style if style in STYLES else STYLES[0]
        for name in STYLES:
            if name == style:
                self.add_css_class(name)
            else:
                self.remove_css_class(name)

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
        self._shade.add_css_class('shade-in')
        after_drawn(self, SHADE_IN + 60, lambda: self._shade.remove_css_class('shade-in'))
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
        if drags_window(self.pick(x, y, Gtk.PickFlags.DEFAULT)):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _on_hidden(self):
        if self.chat.chat.get_root() is self:
            self.chat.take_content_back()
            self.chat.hidden_at = time.monotonic()
