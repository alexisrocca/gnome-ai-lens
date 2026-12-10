"""The conversation on screen: a scrolling message list that follows the end."""

import time

from gi.repository import Adw, GLib, Gtk, Pango

from ..desktop.shortcuts import extension_settings
from .formatting import duration
from .widgets import AssistantMessage, ChatNotice, PermissionCard, StepGroup, StepRow, UserMessage

ELAPSED_AFTER = 3  # seconds before the indicator shows how long it has been waiting


def widget_for_item(item, media_dir):
    """The widget for an item stored in the history (see history.py)."""
    kind = item.get('kind')
    if kind == 'user':
        shots = [(media_dir / shot['file'], shot.get('source', ''))
                 for shot in item.get('images') or []]
        return UserMessage(item.get('text', ''), shots)
    if kind == 'assistant':
        message = AssistantMessage(item['text'])
        message.finish()
        return message
    if kind == 'tool':
        row = StepRow(item['name'], item.get('input') or {})
        if 'output' in item:
            row.done(item['output'], item.get('error'))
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
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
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

    def add(self, widget):
        """Add to the end; a step joins the previous ones if they are just before it."""
        if isinstance(widget, StepRow):
            group = self._messages.get_last_child()
            if not isinstance(group, StepGroup):
                group = StepGroup()
                self._messages.append(group)
            group.add(widget)
        else:
            self._messages.append(widget)
        self.set_visible_child_name('chat')

    def clear(self):
        while child := self._messages.get_first_child():
            self._messages.remove(child)
        self.set_status(None)
        self.set_visible_child_name('empty')

    def show_items(self, items, media_dir):
        self.clear()
        for item in items:
            self.add(widget_for_item(item, media_dir))
        self.follow()

    def last(self):
        return self._messages.get_last_child()

    def children(self):
        child = self._messages.get_first_child()
        while child:
            yield child
            child = child.get_next_sibling()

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

    def follow(self):
        """Follow the end of the conversation again."""
        self._stick = True

    def scroll_to_end(self):
        self.follow()
        self._adj.set_value(self._adj.get_upper() - self._adj.get_page_size())

    def _on_scrolled(self, adj):
        self._stick = adj.get_value() + adj.get_page_size() >= adj.get_upper() - 40
        self._to_end.set_visible(not self._stick)

    def _on_grew(self, adj, _pspec):
        if self._stick:
            GLib.idle_add(lambda: adj.set_value(adj.get_upper() - adj.get_page_size()) or False)
