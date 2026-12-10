"""The immersive view: the whole chat on the right edge of the screen, over a shade that
darkens towards the edge (the chat shortcut).

It does not copy the chat: the main window lends it its content (history, search,
menu, composer and status bar) while the view is open, so everything works the
same. Each part of the conversation is shown as a bubble on the shade. GNOME Shell
(the extension) docks the window to the right edge at the height of the screen,
which a Wayland app cannot do by itself: it finds it by its title, IMMERSIVE_TITLE.
"""

import time

from gi.repository import Adw, GLib, Gtk

IMMERSIVE_TITLE = 'GNOME AI Lens · Vista inmersiva'  # the extension looks for this title
VIEW_WIDTH = 760      # the window, shade included
CONTENT_WIDTH = 480    # the chat, against the right edge
RECENT = 30 * 60       # seconds after closing the chat during which it is continued
DURATION = 260         # ms of the slide in and out


class ImmersiveView(Adw.Window):
    def __init__(self, app, chat):
        # The extension sets the height; this one is only for the first frame.
        super().__init__(application=app, title=IMMERSIVE_TITLE, hide_on_close=True,
                         default_width=VIEW_WIDTH, default_height=720,
                         width_request=CONTENT_WIDTH, height_request=1)
        self.add_css_class('immersive')
        self.chat = chat
        # The chat's own actions (retry, search, export…) work from its content here.
        self.insert_action_group('win', chat)

        self._shade = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                                   transition_duration=DURATION,
                                   child=Gtk.Box(css_classes=['immersive-shade'],
                                                 hexpand=True, vexpand=True))
        # A click on the shade, outside the chat, closes the view.
        click = Gtk.GestureClick()
        click.connect('released', lambda *a: self.close())
        self._shade.add_controller(click)
        self._slot = Adw.Bin(width_request=CONTENT_WIDTH, css_classes=['immersive-content'])
        self._slide = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT,
                                   transition_duration=DURATION, child=self._slot,
                                   halign=Gtk.Align.END)
        self._slide.connect('notify::child-revealed', lambda r, _p: self._on_slid())
        overlay = Gtk.Overlay(child=self._shade)
        overlay.add_overlay(self._slide)
        self.set_content(overlay)
        chat.add_window_controllers(self)
        self.connect('close-request', lambda w: self._slide_out())
        self.connect('notify::visible', lambda w, _p: w.get_visible() or w._on_hidden())
        self.connect('map', lambda w: GLib.idle_add(self._slide_in))

    @property
    def recent(self):
        """Whether the current conversation is continued: it is open, or the chat was
        closed a short while ago. Otherwise the view opens with a new one."""
        chat = self.chat
        return chat.get_visible() or time.monotonic() - chat.hidden_at < RECENT

    @property
    def shown(self):
        """Fully in (the slide finished)."""
        return self.get_visible() and self._slide.get_child_revealed()

    def open(self):
        if self.get_visible():
            self.present()
            return
        chat = self.chat
        if chat.conversation.items and not self.recent:
            chat.new_conversation()
        chat.set_visible(False)
        chat.lend_content(self._slot)
        for revealer in (self._shade, self._slide):  # start from out of sight
            revealer.set_transition_duration(0)
            revealer.set_reveal_child(False)
            revealer.set_transition_duration(DURATION)
        self.present()
        chat.focus_input()

    def hide_now(self):
        """Hide it without the slide (to show the chat in its window right away)."""
        self.set_visible(False)

    def _slide_in(self):
        self._shade.set_reveal_child(True)
        self._slide.set_reveal_child(True)
        return GLib.SOURCE_REMOVE

    def _slide_out(self):
        if self._slide.get_reveal_child():
            self._shade.set_reveal_child(False)
            self._slide.set_reveal_child(False)
        self._on_slid()
        return True  # hidden when the slide ends

    def _on_slid(self):
        if not self._slide.get_reveal_child() and not self._slide.get_child_revealed():
            self.set_visible(False)

    def _on_hidden(self):
        if self.chat.chat.get_root() is self:
            self.chat.take_content_back()
            self.chat.hidden_at = time.monotonic()
