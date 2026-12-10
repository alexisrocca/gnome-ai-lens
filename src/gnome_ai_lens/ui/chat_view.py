"""The conversation on screen: a scrolling message list that follows the end.

Long conversations open with their latest items; older ones are added as the user
scrolls up. Scrolling is animated: following new content, jumping to the end or to
a search result, and the mouse wheel (touchpads keep GTK's own kinetic scrolling).
A conversation just shown opens at its end, with no scrolling to be seen.
"""

import time

from gi.repository import Adw, Gdk, GLib, Graphene, Gtk, Pango

from ..desktop.shortcuts import extension_settings
from .formatting import duration
from .widgets import (
    AssistantMessage,
    ChatNotice,
    PermissionCard,
    StepGroup,
    StepRow,
    TaskList,
    ThinkingBlock,
    UserMessage,
)

ELAPSED_AFTER = 3   # seconds before the indicator shows how long it has been waiting
FIRST_ITEMS = 60    # items shown when a conversation opens
OLDER_BATCH = 40    # items added each time the user reaches the top
LOAD_MARGIN = 400   # px from the top at which older items are added
SCROLL_MS = 220     # smooth scroll duration


def widget_for_item(item, media_dir):
    """The widget for an item stored in the history (see history.py)."""
    kind = item.get('kind')
    if kind == 'user':
        shots = [(media_dir / shot['file'], shot.get('source', ''))
                 for shot in item.get('images') or []]
        files = [(f['path'], f.get('name') or f['path']) for f in item.get('files') or []]
        return UserMessage(item.get('text', ''), shots, files, item.get('time'))
    if kind == 'assistant':
        message = AssistantMessage(item['text'])
        message.finish({key: item[key] for key in ('model', 'seconds', 'time') if key in item})
        return message
    if kind == 'thinking':
        block = ThinkingBlock(item.get('text', ''))
        block.finish()
        return block
    if kind == 'tool':
        if item['name'] == 'TodoWrite':
            return TaskList(item.get('input') or {})
        row = StepRow(item['name'], item.get('input') or {})
        if 'output' in item:
            row.done(item['output'], item.get('error'),
                     [media_dir / name for name in item.get('images') or []])
        else:
            row.done('(sin resultado)', True)
        return row
    if kind == 'permission':
        card = PermissionCard(item['request'])
        card.close(item.get('verdict') or 'Sin respuesta')
        return card
    return ChatNotice(item.get('text', ''), error=kind == 'error')


def shortcut_label(settings, key):
    """'Super+Shift+A' for the shortcut stored in the extension schema, or None."""
    accels = settings.get_strv(key) if settings else []
    ok, keyval, mods = Gtk.accelerator_parse(accels[0]) if accels else (False, 0, 0)
    return Gtk.accelerator_get_label(keyval, mods) if ok and keyval else None


def searchable_text(widget):
    """The text a search looks at in a top-level chat widget ('' for none)."""
    if isinstance(widget, (UserMessage, AssistantMessage, ThinkingBlock)):
        return widget.text
    if isinstance(widget, ChatNotice):
        return next((label.get_text() for label in labels_in(widget)), '')
    return ''


def labels_in(widget):
    """Every Gtk.Label inside a widget, in order."""
    child = widget.get_first_child()
    while child:
        if isinstance(child, Gtk.Label):
            yield child
        yield from labels_in(child)
        child = child.get_next_sibling()


class ChatView(Gtk.Stack):
    """Messages in a scroller that follows the end, the empty state, an indicator of
    what the agent is doing (and for how long) and a button to jump back to the end
    after scrolling up. Consecutive steps are grouped in a StepGroup."""

    def __init__(self):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self._stick = True
        self._status_text = None
        self._status_since = 0.0
        self._ticker = 0
        self._older: list = []          # items not displayed yet (the oldest)
        self._media_dir = None
        self._anchor = None             # (upper, value) while older items are added on top
        self._animation = None
        self._animating_to_end = False
        self._settling = False          # at the end without animating (stay_at_end)
        self._matches: list = []
        self._match = -1
        self._messages = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                                 css_classes=['messages'])
        self._status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=['dim-label'])
        self._thinking = Gtk.Box(spacing=8, visible=False, css_classes=['thinking'])
        self._thinking.append(Adw.Spinner())
        self._thinking.append(self._status)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12,
                         margin_bottom=16, margin_start=16, margin_end=16)
        column.append(self._messages)
        column.append(self._thinking)
        clamp = Adw.Clamp(maximum_size=760, tightening_threshold=560, child=column,
                          valign=Gtk.Align.END)
        # Mouse wheel: animated here, before the scroller jumps (inner scrollers, such as
        # a long tool output, still get their events first).
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.connect('scroll', self._on_wheel)
        clamp.add_controller(wheel)
        self._scroller = scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                       vexpand=True, child=clamp)
        self._adj = adj = scroller.get_vadjustment()
        adj.connect('value-changed', self._on_scrolled)
        adj.connect('notify::upper', self._on_grew)
        self._to_end = Gtk.Button(icon_name='go-bottom-symbolic', tooltip_text='Ir al final',
                                  halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=12,
                                  visible=False, css_classes=['circular', 'osd', 'to-end'])
        self._to_end.connect('clicked', lambda b: self.scroll_to_end())
        chat = Gtk.Overlay(child=scroller)
        chat.add_overlay(self._to_end)

        self._empty = Adw.StatusPage(icon_name='local.arocca.GnomeAILens-symbolic',
                                     title='Marcá algo en pantalla', css_classes=['compact'])
        self._empty.set_child(Gtk.Button(label='Marcar zona de pantalla', action_name='app.capture',
                                         halign=Gtk.Align.CENTER,
                                         css_classes=['pill', 'suggested-action']))
        self._settings = extension_settings()
        if self._settings:
            self._settings.connect('changed::capture-shortcut', lambda *a: self._describe_empty())
        self._describe_empty()
        self.add_named(self._empty, 'empty')
        self.add_named(chat, 'chat')

    def _describe_empty(self):
        label = shortcut_label(self._settings, 'capture-shortcut')
        how = (f'Apretá <b>{GLib.markup_escape_text(label)}</b> desde cualquier lado'
               if label else 'Usá el botón')
        self._empty.set_description(f'{how} y marcá una zona, o hacé clic en una ventana para '
                                    'mandarla entera. También podés escribir directamente.')

    # --- content

    def add(self, widget):
        """Add to the end (appearing with a short animation); a step joins the previous
        ones if they are just before it, and a new task list folds the older ones."""
        self._latest_reply(None)
        self._settling = False
        widget.add_css_class('appear')
        GLib.timeout_add(400, lambda: widget.remove_css_class('appear') or False)
        self._place(self._messages, widget, self._messages.get_last_child(), newest=True)
        self.set_visible_child_name('chat')

    def _latest_reply(self, reply):
        """Mark the reply that may be answered again (None: none)."""
        for child in reversed(list(self.children())):
            if isinstance(child, AssistantMessage) and child.latest:
                child.set_latest(False)
                break
        if reply is not None:
            reply.set_latest(True)

    def reply_finished(self, reply):
        """A reply was completed: if nothing came after it, it is the latest one."""
        if self._messages.get_last_child() is reply:
            self._latest_reply(reply)

    def _place(self, box, widget, last, newest=False):
        """Put widget after `last` in box (None: first), grouping steps. Returns what is
        now in its place. newest: it is the latest item, so it folds older task lists."""
        if isinstance(widget, StepRow):
            if not isinstance(last, StepGroup):
                group = StepGroup()
                box.insert_child_after(group, last)
                last = group
            last.add(widget)
            return last
        if isinstance(widget, TaskList) and newest:
            for child in self.children():
                if isinstance(child, TaskList):
                    child.set_expanded(False)
        box.insert_child_after(widget, last)
        return widget

    def clear(self):
        while child := self._messages.get_first_child():
            self._messages.remove(child)
        self._older = []
        self._matches, self._match = [], -1
        self.set_status(None)
        self.set_visible_child_name('empty')

    def show_items(self, items, media_dir):
        """Show a stored conversation: its latest items now, the rest when scrolling up."""
        self.clear()
        self._media_dir = media_dir
        self._older = list(items[:-FIRST_ITEMS]) if len(items) > FIRST_ITEMS else []
        last = None
        for item in items[-FIRST_ITEMS:]:
            last = self._place(self._messages, widget_for_item(item, media_dir), last, newest=True)
        if isinstance(last, AssistantMessage):
            last.set_latest(True)
        if items:
            self.set_visible_child_name('chat')
        self.stay_at_end()

    @property
    def has_older(self):
        return bool(self._older)

    def load_older(self, count=OLDER_BATCH):
        """Add up to `count` older items on top, keeping what is on screen in place."""
        if not self._older:
            return
        batch, self._older = self._older[-count:], self._older[:-count]
        self._anchor = (self._adj.get_upper(), self._adj.get_value())
        previous = None  # in order, before the first widget displayed so far
        for item in batch:
            previous = self._place(self._messages, widget_for_item(item, self._media_dir), previous)

    def load_all(self):
        while self._older:
            self.load_older(len(self._older))

    def last(self):
        return self._messages.get_last_child()

    def children(self):
        child = self._messages.get_first_child()
        while child:
            yield child
            child = child.get_next_sibling()

    def latest(self, count):
        """The last `count` items, oldest first, or the empty page if there are none."""
        if self.get_visible_child_name() == 'empty':
            return [self._empty]
        return list(self.children())[-count:]

    # --- status

    def set_status(self, text):
        """Show at the end of the chat what the agent is doing (None: nothing); after a
        few seconds it also shows how long it has been at it."""
        if text and not self._status_text:
            self._status_since = time.monotonic()
        self._status_text = text or None
        self._thinking.set_visible(bool(text))
        if text and not self._ticker:
            self._ticker = GLib.timeout_add_seconds(1, self._tick)
        elif not text and self._ticker:
            GLib.source_remove(self._ticker)
            self._ticker = 0
        self._tick()

    def _tick(self):
        if not self._status_text:
            self._status.set_label('')
            return GLib.SOURCE_REMOVE
        elapsed = time.monotonic() - self._status_since
        label = self._status_text
        if elapsed >= ELAPSED_AFTER:
            label += f' · {duration(elapsed)}'
        self._status.set_label(label)
        return GLib.SOURCE_CONTINUE

    # --- search

    def search(self, query):
        """Mark the messages that contain query (case-insensitive) and go to the last
        one. Returns how many there are."""
        self._clear_match()
        query = query.strip().lower()
        self._matches, self._match = [], -1
        if not query:
            return 0
        self.load_all()
        self._query = query
        self._matches = [w for w in self.children() if query in searchable_text(w).lower()]
        if self._matches:
            self.goto_match(len(self._matches) - 1)
        return len(self._matches)

    @property
    def match_position(self):
        """(current, total), current counted from 1 (0 if none)."""
        return self._match + 1, len(self._matches)

    def goto_match(self, index):
        if not self._matches:
            return
        self._clear_match()
        self._match = index % len(self._matches)
        widget = self._matches[self._match]
        widget.add_css_class('search-current')
        for label in labels_in(widget):
            start = label.get_text().lower().find(self._query)
            if start >= 0 and label.get_selectable():
                label.select_region(start, start + len(self._query))
                break
        found, point = widget.compute_point(self._messages, Graphene.Point())
        if found:
            self._stick = False
            self.scroll_to(max(point.y - 24, 0))

    def end_search(self):
        self._clear_match()
        self._matches, self._match = [], -1

    def _clear_match(self):
        if 0 <= self._match < len(self._matches):
            widget = self._matches[self._match]
            widget.remove_css_class('search-current')
            for label in labels_in(widget):
                if label.get_selectable():
                    label.select_region(0, 0)

    # --- scrolling

    def follow(self):
        """Follow the end of the conversation again."""
        self._stick = True

    def stay_at_end(self):
        """Go to the end at once and stay there, without animating, while what is shown
        is laid out (it grows as it does): until something is added or the user
        scrolls."""
        self.follow()
        self._settling = True
        self._jump_to_end()

    def scroll_to_end(self):
        self.follow()
        self.scroll_to(self._end(), to_end=True)

    def scroll_to(self, value, to_end=False):
        """Scroll smoothly to value (instantly while the window is not on screen)."""
        self._settling = False
        value = min(max(value, self._adj.get_lower()), self._end())
        if self._animation:
            self._animation.pause()
        if not self.get_mapped():
            self._adj.set_value(value)
            return
        self._animating_to_end = to_end
        target = Adw.PropertyAnimationTarget.new(self._adj, 'value')
        self._animation = Adw.TimedAnimation.new(self, self._adj.get_value(), value, SCROLL_MS, target)
        self._animation.set_easing(Adw.Easing.EASE_OUT_CUBIC)
        self._animation.connect('done', self._on_animation_done)
        self._animation.play()

    def _on_animation_done(self, _animation):
        self._animating_to_end = False
        self._on_scrolled(self._adj)

    def _end(self):
        return max(self._adj.get_upper() - self._adj.get_page_size(), self._adj.get_lower())

    def _jump_to_end(self):
        if self._animation:
            self._animation.pause()
        GLib.idle_add(lambda: self._adj.set_value(self._end()) or False)

    @property
    def animating(self):
        return bool(self._animation and self._animation.get_state() == Adw.AnimationState.PLAYING)

    def _on_wheel(self, controller, _dx, dy):
        if controller.get_unit() != Gdk.ScrollUnit.WHEEL or not dy:
            return False  # touchpad: GTK's kinetic scrolling is already smooth
        step = self._adj.get_page_size() ** (2 / 3)
        start = self._animation.get_value_to() if self.animating else self._adj.get_value()
        if dy < 0:
            self._stick = False
        self.scroll_to(start + dy * step)
        return True

    def _on_scrolled(self, adj):
        if self._animating_to_end and self.animating:
            return  # on its way to the end: keep following
        self._stick = adj.get_value() + adj.get_page_size() >= adj.get_upper() - 40
        self._to_end.set_visible(not self._stick)
        if self._older and adj.get_value() < LOAD_MARGIN and self._anchor is None:
            GLib.idle_add(lambda: self.load_older() or False)

    def _on_grew(self, adj, _pspec):
        if self._anchor is not None:  # older items went on top: keep the view in place
            upper, value = self._anchor
            self._anchor = None
            adj.set_value(value + adj.get_upper() - upper)
            return
        if self._stick:
            GLib.idle_add(self._follow_end)

    def _follow_end(self):
        if self._stick and self._settling:
            self._adj.set_value(self._end())
        elif self._stick:
            self.scroll_to(self._end(), to_end=True)
        return GLib.SOURCE_REMOVE
