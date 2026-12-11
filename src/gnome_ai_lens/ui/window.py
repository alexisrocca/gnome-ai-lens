"""Main window: builds the interface and displays what the controller tells it.

The conversation logic (messages, Claude Code events, history) lives in
conversation.ConversationController; this class implements ConversationView.
"""

import re
import shutil
import time
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from ..config import save_config
from ..conversation import Conversation, ConversationController, History
from .chat_view import IMMERSIVE_MARGIN, RECENT_COUNT, ChatView, widget_for_item
from .composer import Composer, clean_pasted
from .history_panel import HistoryPanel
from .status_bar import StatusBar
from .widgets import AssistantMessage, PermissionCard, StepRow, TaskList, ThinkingBlock
from .window_picker import WindowPicker

APP_TITLE = 'GNOME AI Lens'
MIN_WIDTH, MIN_HEIGHT = 360, 420
CONTENT_WIDTH = 760   # the chat column, the composer and the status bar line up
BAR_INSET = 3         # px the bottom bar's content is inset from its edges (libadwaita)
COMPACT_WIDTH = 480   # below this, the status bar shortens its labels
SHORT_HEIGHT = 560    # below this, the composer grows less


def types_text(keyval, state):
    """A key that writes a character (not a shortcut, nor a space that presses buttons)."""
    if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                | Gdk.ModifierType.SUPER_MASK):
        return False
    char = chr(Gdk.keyval_to_unicode(keyval))
    return char.isprintable() and not char.isspace()


class LensWindow(Adw.ApplicationWindow):
    def __init__(self, app, config: dict, config_path, history: History):
        super().__init__(application=app, title=APP_TITLE, hide_on_close=True,
                         default_width=max(config.get('window_width') or 500, MIN_WIDTH),
                         default_height=max(config.get('window_height') or 720, MIN_HEIGHT),
                         width_request=MIN_WIDTH, height_request=MIN_HEIGHT)
        self.config = config
        self.config_path = config_path
        self.history = history
        self._reply: AssistantMessage | None = None  # reply currently arriving
        self._thinking: ThinkingBlock | None = None  # reasoning currently arriving
        self._tools: dict[str, StepRow | TaskList] = {}
        self._cards: dict[str, PermissionCard] = {}
        self._queued = None        # (text, attachments) to send when the reply ends
        self._models = {}          # provider id -> [(id, name)] as the agent reported them

        self.chat = ChatView()
        self.chat.connect('open', lambda c, conv: self.open_conversation(conv))
        self.window_picker = WindowPicker()
        self.window_picker.connect('refresh', lambda p: app.list_windows(self._on_windows))
        self.window_picker.connect('picked', lambda p, value: app.attach_window(value))
        self.composer = Composer(self.window_picker)
        self.composer.connect('submit', lambda c, prompt: self.send(prompt))
        self.composer.connect('stop', lambda c: self.controller.interrupt())
        self.composer.connect('empty-enter', lambda c: self._answer_pending(True))
        self.composer.connect('send-now', lambda c: self.controller.interrupt())
        self.composer.connect('unqueue', lambda c: self._unqueue())
        self.composer.sent_messages = self.sent_messages
        self.status_bar = StatusBar()
        self.status_bar.connect('provider-changed', lambda b, provider: self.set_provider(provider))
        self.status_bar.connect('effort-changed', lambda b, effort: self.set_effort(effort or None))
        self.status_bar.connect('model-changed', lambda b, model: self.set_model(model or None))
        self._provider = None  # the current conversation's agent (set by the controller)
        self.history_panel = HistoryPanel()
        self.history_panel.connect('open', lambda p, conv: self.open_conversation(conv))
        self.history_panel.connect('delete', lambda p, conv: self.delete_conversation(conv))
        self.history_panel.set_conversations(history.load_all())
        self._conversation_shown = []  # callbacks (connect_conversation_shown)
        self._appearance_changed = []  # callbacks (connect_appearance_changed)
        self._build()
        self.controller = ConversationController(config, history, self)
        self.hidden_at = float('-inf')  # when the window was last hidden (monotonic)
        self.connect('notify::visible', lambda w, _p: w.get_visible() or w._on_hidden())
        clean_pasted()

    def _build(self):
        header = Adw.HeaderBar()
        self._title = Adw.WindowTitle(title=APP_TITLE)
        header.set_title_widget(self._title)
        # In the immersive view the title goes on the left, in the chat's column, and
        # there is none for an empty conversation.
        self._immersive_title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                          visible=False, css_classes=['immersive-title'])
        header.pack_start(self._immersive_title)
        self._sidebar_button = sidebar_button = Gtk.ToggleButton(icon_name='sidebar-show-symbolic',
                                                                 tooltip_text='Historial (F9)')
        header.pack_start(sidebar_button)
        self._new_button = Gtk.Button(icon_name='list-add-symbolic', action_name='app.new',
                                      tooltip_text='Nueva conversación (Ctrl+N)')
        header.pack_start(self._new_button)
        menu = Gio.Menu()
        menu.append('Nueva conversación', 'app.new')
        menu.append('Historial', 'app.history')
        menu.append('Buscar en la conversación', 'win.search')
        menu.append('Exportar a Markdown…', 'win.export')
        menu.append('Preferencias', 'app.preferences')
        menu.append('Salir', 'app.quit')
        # Not in the immersive view: everything in it is in the window too.
        self._menu_button = Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu,
                                           tooltip_text='Menú')
        header.pack_end(self._menu_button)
        # Only in the immersive view: back to the window.
        self._to_window = Gtk.Button(icon_name='adw-external-link-symbolic', action_name='app.show',
                                     tooltip_text='Abrir en una ventana', visible=False)
        header.pack_end(self._to_window)
        self._header = header

        # Ctrl+F: search in the conversation.
        self._search_entry = Gtk.SearchEntry(placeholder_text='Buscar en la conversación',
                                             hexpand=True)
        self._search_entry.connect('search-changed', lambda e: self._search(e.get_text()))
        self._search_entry.connect('activate', lambda e: self._next_match(-1))
        self._search_entry.connect('next-match', lambda e: self._next_match(1))
        self._search_entry.connect('previous-match', lambda e: self._next_match(-1))
        self._search_entry.connect('stop-search', lambda e: self.close_search())
        self._search_count = Gtk.Label(css_classes=['dim-label', 'numeric', 'caption'])
        previous = Gtk.Button(icon_name='go-up-symbolic', tooltip_text='Anterior (Enter)',
                              css_classes=['flat', 'circular'])
        previous.connect('clicked', lambda b: self._next_match(-1))
        following = Gtk.Button(icon_name='go-down-symbolic', tooltip_text='Siguiente (Mayús+Enter)',
                               css_classes=['flat', 'circular'])
        following.connect('clicked', lambda b: self._next_match(1))
        search_box = Gtk.Box(spacing=6)
        for child in (self._search_entry, self._search_count, previous, following):
            search_box.append(child)
        self._search_bar = Gtk.SearchBar(child=Adw.Clamp(maximum_size=CONTENT_WIDTH, child=search_box),
                                         show_close_button=True)
        self._search_bar.connect_entry(self._search_entry)
        self._search_bar.connect('notify::search-mode-enabled',
                                 lambda bar, _p: bar.get_search_mode() or self._search_closed())

        view = Adw.ToolbarView(content=self.chat)
        view.add_top_bar(header)
        view.add_top_bar(self._search_bar)
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bottom.append(self.composer)
        bottom.append(self.status_bar)
        view.add_bottom_bar(Adw.Clamp(maximum_size=CONTENT_WIDTH, child=bottom))

        # The chat side adapts to its own size (with the history open it is narrower
        # than the window): compact status bar, shorter composer.
        content = Adw.BreakpointBin(child=view, width_request=MIN_WIDTH - 40,
                                    height_request=MIN_HEIGHT - 60)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f'max-width: {COMPACT_WIDTH}sp'))
        narrow.add_setter(self.status_bar, 'compact', True)
        short = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f'max-height: {SHORT_HEIGHT}sp'))
        short.add_setter(self.composer.input_scroller, 'max-content-height', Composer.MAX_HEIGHT_SHORT)
        both = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(
            f'max-width: {COMPACT_WIDTH}sp and max-height: {SHORT_HEIGHT}sp'))
        both.add_setter(self.status_bar, 'compact', True)
        both.add_setter(self.composer.input_scroller, 'max-content-height', Composer.MAX_HEIGHT_SHORT)
        for breakpoint in (narrow, short, both):  # the last one that matches applies
            content.add_breakpoint(breakpoint)

        # In narrow windows the history overlays the chat.
        self._split = Adw.OverlaySplitView(sidebar=self.history_panel, content=content,
                                           min_sidebar_width=220, max_sidebar_width=300)
        self._split.bind_property('show-sidebar', sidebar_button, 'active',
                                  GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        self._split.connect('notify::collapsed',
                            lambda split, _p: split.set_show_sidebar(not split.get_collapsed()))
        # Dragging files over the window: where they go.
        drop_hint = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                            valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        drop_hint.append(Gtk.Image(icon_name='mail-attachment-symbolic', pixel_size=48))
        drop_hint.append(Gtk.Label(label='Soltá para adjuntar', css_classes=['title-2']))
        self._drop_zone = Gtk.Revealer(child=Gtk.Box(css_classes=['drop-zone'], hexpand=True,
                                                     vexpand=True),
                                       transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                                       transition_duration=120, can_target=False)
        self._drop_zone.get_child().append(drop_hint)
        drop_hint.set_hexpand(True)
        overlay = Gtk.Overlay(child=self._split)
        overlay.add_overlay(self._drop_zone)
        self._toasts = Adw.ToastOverlay(child=overlay)
        self.set_content(self._toasts)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 640sp'))
        narrow.add_setter(self._split, 'collapsed', True)
        self.add_breakpoint(narrow)

        self.add_window_controllers(self)
        edit = Gio.SimpleAction.new('edit-message', GLib.VariantType.new('s'))
        edit.connect('activate', lambda a, text: self.composer.set_text(text.get_string()))
        self.add_action(edit)
        for name, callback in [('retry', lambda *a: self.retry()),
                               ('search', lambda *a: self.open_search()),
                               ('export', lambda *a: self.export_conversation()),
                               ('pick-window', lambda *a: self.composer.show_window_picker()),
                               ('attach-files', lambda *a: self.composer.choose_files())]:
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            self.add_action(action)

    def add_window_controllers(self, window):
        """What the window that shows the chat handles: this one, or the immersive view."""
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect('drop', self._on_drop)
        drop.connect('enter', lambda *a: self._drop_zone.set_reveal_child(True)
                     or Gdk.DragAction.COPY)
        drop.connect('leave', lambda *a: self._drop_zone.set_reveal_child(False))
        window.add_controller(drop)
        # Typing with the focus anywhere else (the chat, a button) writes in the composer.
        typing = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        typing.connect('key-pressed', self._type_in_composer)
        window.add_controller(typing)
        shortcuts = Gtk.ShortcutController()
        for trigger, callback in [('Escape', self._on_escape),
                                  ('<Control>f', lambda *a: self.open_search() or True),
                                  ('<Control>g', lambda *a: self._next_match(1) or True),
                                  ('<Control><Shift>g', lambda *a: self._next_match(-1) or True)]:
            shortcuts.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string(trigger),
                                                    Gtk.CallbackAction.new(callback)))
        window.add_controller(shortcuts)

    # --- the immersive view borrows the content

    @property
    def header(self):
        return self._header

    @property
    def host(self):
        """The window showing the chat: this one, or the immersive view."""
        return self._toasts.get_root() or self

    def lend_content(self, slot):
        """Move the whole chat into the immersive view's slot (an Adw.Bin)."""
        self._was_collapsed = self._split.get_collapsed()
        self.set_content(None)
        slot.set_child(self._toasts)
        self._split.set_collapsed(True)  # the history goes over the chat…
        self._split.set_sidebar_position(Gtk.PackType.END)  # …from the screen's edge
        for button in (self._sidebar_button, self._new_button):  # on the edge's side
            self._header.remove(button)
            self._header.pack_end(button)
        # Only the way back to the window: no close button nor menu (Esc, a click
        # outside or the shortcut close it; the menu is in the window).
        self._header.set_decoration_layout('')
        self._menu_button.set_visible(False)
        self.history_panel.header.set_decoration_layout('')  # not a window of its own
        self._to_window.set_visible(True)
        self._title.set_visible(False)
        self._immersive_title.set_visible(True)
        self._header.add_css_class('immersive-header')
        self.status_bar.set_property('minimal', True)
        self._set_edges(IMMERSIVE_MARGIN - BAR_INSET, 16)
        self.chat.set_recent(self.history_panel.recent(RECENT_COUNT))
        self.chat.set_immersive(True)
        # Conversations come and go at once there (the view pops their bubbles in).
        self.chat.set_transition_type(Gtk.StackTransitionType.NONE)
        self.chat.stay_at_end()  # it reflows to the view's width: no scrolling to be seen

    def take_content_back(self):
        self._toasts.get_parent().set_child(None)
        self.set_content(self._toasts)
        self._split.set_collapsed(self._was_collapsed)
        self._split.set_sidebar_position(Gtk.PackType.START)
        for button in (self._sidebar_button, self._new_button):
            self._header.remove(button)
            self._header.pack_start(button)
        self._header.set_decoration_layout(None)
        self._menu_button.set_visible(True)
        self.history_panel.header.set_decoration_layout(None)
        self._to_window.set_visible(False)
        self._title.set_visible(True)
        self._immersive_title.set_visible(False)
        self._header.remove_css_class('immersive-header')
        self.status_bar.set_property('minimal', False)
        self._set_edges(None, None)
        self.chat.set_immersive(False)
        self.chat.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.chat.stay_at_end()

    def _set_edges(self, side, bottom):
        """The composer's and the status bar's margins (None: the window's)."""
        for widget, default in ((self.composer, 12), (self.status_bar, 14)):
            widget.set_margin_start(default if side is None else side)
            widget.set_margin_end(default if side is None else side)
        self.status_bar.set_margin_bottom(6 if bottom is None else bottom)
        # Apart from the composer: under the immersive view's taller one it read as
        # part of it.
        self.status_bar.set_margin_top(0 if bottom is None else 8)

    @property
    def history_shown(self):
        return self._split.get_show_sidebar()

    def bubbles(self, count=6):
        """The latest parts of the conversation (or its empty page), the latest first:
        what the immersive view pops in, from the bottom up."""
        return self.chat.latest(count)[::-1]

    def connect_history_shown(self, callback):
        """Call callback() when the history is shown or hidden."""
        self._split.connect('notify::show-sidebar', lambda *a: callback())

    def connect_appearance_changed(self, callback):
        """Call callback() when an appearance setting changes (Preferences)."""
        self._appearance_changed.append(callback)

    def appearance_changed(self):
        for callback in self._appearance_changed:
            callback()

    def connect_conversation_shown(self, callback):
        """Call callback() when another conversation (or a new one) takes the chat."""
        self._conversation_shown.append(callback)

    # --- actions (used by the app, shortcuts and panels)

    @property
    def conversation(self) -> Conversation:
        return self.controller.conversation

    @property
    def busy(self) -> bool:
        return self.controller.busy

    def focus_input(self):
        self.composer.focus()

    def _on_hidden(self):
        self.hidden_at = time.monotonic()
        self.remember_size()

    def remember_size(self):
        """Store the window size for the next start (not while maximized)."""
        if self.is_maximized() or self.is_fullscreen():
            return
        width, height = self.get_default_size()
        if (width, height) == (self.config.get('window_width'), self.config.get('window_height')):
            return
        self.config.update(window_width=width, window_height=height)
        save_config(self.config, self.config_path)

    def sent_messages(self):
        """The texts the user sent in this conversation, oldest first (↑/↓ in the composer)."""
        return [item['text'] for item in self.conversation.items
                if item.get('kind') == 'user' and item.get('text')]

    def add_attachment(self, path, source=''):
        self.composer.add_attachment(path, source)

    def show_message(self, text):
        self._toasts.add_toast(Adw.Toast(title=text, timeout=6))

    def _on_windows(self, windows, error):
        if error:
            self.window_picker.set_error(error)
        else:
            self.window_picker.set_windows(windows)

    def toggle_history(self):
        self._split.set_show_sidebar(not self._split.get_show_sidebar())

    def send(self, prompt=''):
        """Send the composer's content (plus a quick action's request). While a reply is
        arriving it waits in a queue and goes as soon as the reply ends."""
        taken = self.composer.take(prompt)
        if taken:
            self.send_message(*taken)

    def send_message(self, text, attachments=()):
        """Send a message (from the composer or the launcher); while a reply is arriving
        it waits in the queue."""
        taken = (text, list(attachments))
        if not self.controller.busy:
            self.controller.send(*taken)
            return
        if self._queued:  # one more while waiting: they go together
            text = '\n\n'.join(t for t in (self._queued[0], taken[0]) if t)
            taken = (text, self._queued[1] + taken[1])
        self._queued = taken
        self.composer.show_queued(taken[0])

    def _send_queued(self):
        if self._queued and not self.controller.busy:
            queued, self._queued = self._queued, None
            self.composer.show_queued(None)
            self.controller.send(*queued)
        return GLib.SOURCE_REMOVE

    def _unqueue(self):
        """Give the waiting message back to the composer instead of sending it."""
        if not self._queued:
            return
        (text, attachments), self._queued = self._queued, None
        self.composer.show_queued(None)
        for path, source in attachments:
            self.composer.add_attachment(path, source)
        self.composer.set_text('\n\n'.join(t for t in (text, self.composer.text.strip()) if t))

    def retry(self):
        if not self.controller.retry():
            self.show_message('Esperá a que termine la respuesta para reintentar.'
                              if self.busy else 'No hay un mensaje para reintentar.')

    def _answer_pending(self, allow):
        """Answer the oldest permission request still open. False if there is none."""
        card = next(iter(self._cards.values()), None)
        if card is None:
            return False
        card.allow() if allow else card.deny()
        return True

    def _on_escape(self, *_args):
        """Esc closes the search, else denies a pending permission, else hides the window
        (or the immersive view)."""
        if self._search_bar.get_search_mode():
            self.close_search()
        elif not self._answer_pending(False):
            self.host.close()
        return True

    # --- search in the conversation

    def open_search(self, query=None):
        self._search_bar.set_search_mode(True)
        if query is not None:
            self._search_entry.set_text(query)
        self._search_entry.grab_focus()

    def close_search(self):
        self._search_bar.set_search_mode(False)

    def _search_closed(self):
        self.chat.end_search()
        self._search_count.set_label('')
        self.focus_input()

    def _search(self, query):
        found = self.chat.search(query)
        self._show_match_count(query, found)

    def _next_match(self, step):
        current, total = self.chat.match_position
        if total:
            self.chat.goto_match(current - 1 + step)
            self._show_match_count(self._search_entry.get_text(), total)

    def _show_match_count(self, query, total):
        current, _total = self.chat.match_position
        self._search_count.set_label(f'{current} de {total}' if total else
                                     ('Sin resultados' if query.strip() else ''))

    # --- export

    def export_conversation(self):
        conversation = self.conversation
        if not conversation.items:
            self.show_message('La conversación está vacía.')
            return
        name = re.sub(r'[/\\:*?"<>|]+', '-', conversation.title or '').strip()[:60]
        name = name or 'conversacion'
        dialog = Gtk.FileDialog(title='Exportar la conversación', initial_name=f'{name}.md')

        def chosen(_dialog, result):
            try:
                path = Path(dialog.save_finish(result).get_path())
            except (GLib.Error, TypeError):
                return  # cancelled, or not a local file
            media = path.with_name(f'{path.stem}_archivos')
            try:
                media_dir = conversation.media_dir
                files = list(media_dir.iterdir()) if media_dir.is_dir() else []
                if files:
                    media.mkdir(exist_ok=True)
                    for file in files:
                        shutil.copy2(file, media / file.name)
                path.write_text(conversation.to_markdown(self._provider.name, media.name))
            except OSError as error:
                self.show_message(f'No se pudo exportar: {error}')
                return
            self.show_message(f'Exportada a {path.name}')

        dialog.save(self.host, None, chosen)

    def set_provider(self, provider_id):
        """Switch the agent for new conversations (and begin one if needed)."""
        if not self.controller.set_provider(provider_id):
            self.status_bar.set_provider(self._provider)  # busy: undo the menu's choice
            self.show_message('Esperá a que termine la respuesta para cambiar de asistente.')
            return
        save_config(self.config, self.config_path)
        self.focus_input()

    def set_model(self, model):
        """Choose the current agent's model (None: its default) and remember it."""
        provider = self._provider
        if not self.controller.set_model(model):
            self.status_bar.set_models([], self.config.get(provider.model_key))  # undo
            self.show_message('Esperá a que termine la respuesta para cambiar de modelo.')
            return
        save_config(self.config, self.config_path)
        self.status_bar.set_models([], model)

    def set_effort(self, effort):
        """Apply an effort level (None: the model's default) and remember it."""
        self.controller.set_effort(effort)
        save_config(self.config, self.config_path)

    def new_conversation(self):
        self.controller.new_conversation()
        self.focus_input()

    def open_conversation(self, conversation):
        if self._split.get_collapsed():
            self._split.set_show_sidebar(False)
        self.controller.open_conversation(conversation)
        self.focus_input()
        query = self.history_panel.query
        if query:  # found by searching the history: show where
            self.open_search(query)

    def delete_conversation(self, conversation):
        self.controller.delete_conversation(conversation)
        self.history_panel.remove(conversation)

    def reload_history(self):
        """After the whole history was deleted from Preferences."""
        self.controller.new_conversation()
        self.history_panel.set_conversations(self.history.load_all())

    def _type_in_composer(self, controller, keyval, _keycode, state):
        focus = controller.get_widget().get_focus()
        if not types_text(keyval, state) or not self.redirects_typing(focus):
            return False
        self.composer.focus()
        return controller.forward(self.composer.input_view)

    def redirects_typing(self, focus):
        """Whether a key typed with this widget focused goes to the composer: not from a
        text field, nor from the composer itself."""
        if focus is None:
            return True
        if isinstance(focus, Gtk.Editable):
            return False
        if isinstance(focus, Gtk.TextView):
            return not focus.get_editable()
        return True

    def _on_drop(self, _target, value, _x, _y):
        self._drop_zone.set_reveal_child(False)
        for file in value.get_files():
            if file.get_path():
                self.add_attachment(file.get_path(), file.get_basename())
        return True

    # --- ConversationView

    def show_conversation(self, conversation):
        self._reply = None
        self._thinking = None
        self._tools.clear()
        if self._search_bar.get_search_mode():
            self.close_search()
        self._cards.clear()
        if not conversation.items:
            self.chat.set_recent(self.history_panel.recent(RECENT_COUNT))
        self.chat.show_items(conversation.items, conversation.media_dir)
        for callback in self._conversation_shown:
            callback()
        self._show_title(conversation)
        if conversation.items:
            self.history_panel.select(conversation)
        else:
            self.history_panel.unselect()

    def add_item(self, item):
        if item.get('kind') == 'user':
            self.chat.follow()  # what the user sends is always visible
        self.chat.add(widget_for_item(item, self.conversation.media_dir))

    def begin_reply(self):
        self._reply = AssistantMessage()
        self.chat.add(self._reply)

    def append_reply(self, chunk):
        if self._reply:
            self._reply.append_text(chunk)

    def end_reply(self, meta=None):
        if self._reply:
            self._reply.finish(meta)
            self.chat.reply_finished(self._reply)
            self._reply = None

    def begin_thinking(self):
        self._thinking = ThinkingBlock()
        self.chat.add(self._thinking)

    def append_thinking(self, chunk):
        if self._thinking:
            self._thinking.append_text(chunk)

    def end_thinking(self, seconds=None):
        if self._thinking:
            self._thinking.finish(seconds)
            self._thinking = None

    def add_tool(self, tool_id, name, tool_input):
        row = TaskList(tool_input) if name == 'TodoWrite' else StepRow(name, tool_input)
        self._tools[tool_id] = row
        self.chat.add(row)

    def finish_tool(self, tool_id, output, error, images=()):
        row = self._tools.pop(tool_id, None)
        if row:
            row.done(output, error, images)

    def ask_permission(self, request_id, request):
        def answered(allow, rules):
            self._cards.pop(request_id, None)
            self.controller.answer_permission(request_id, allow, rules)

        self._cards[request_id] = card = PermissionCard(request, answered)
        self.chat.follow()
        self.chat.add(card)

    def close_permission(self, request_id, verdict):
        card = self._cards.pop(request_id, None)
        if card:
            card.close(verdict)

    def show_status(self, busy, text, inline):
        self._title.set_subtitle(text or '')
        self.chat.set_status(text if inline else None)
        self.composer.set_busy(busy)
        if not busy and self._queued:
            GLib.idle_add(self._send_queued)  # after the controller finishes this event

    def conversation_changed(self, conversation):
        self.history_panel.touch(conversation)
        self._show_title(conversation)

    def _show_title(self, conversation):
        self._title.set_title(conversation.title or APP_TITLE)
        self._immersive_title.set_label(conversation.title or '')
        self._immersive_title.set_tooltip_text(conversation.title or None)

    def notify(self, title, body):
        self.get_application().notify_if_hidden(title, body)

    def show_context(self, usage):
        self.status_bar.set_context(usage)

    def show_limits(self, limits):
        self.status_bar.set_limits(limits)

    def show_effort(self, effort):
        self.status_bar.set_effort(self.config.get(self._provider.effort_key), effort)

    def show_models(self, provider, models):
        self._models[provider.id] = models
        if provider is self._provider:
            self.status_bar.set_models(models, self.config.get(provider.model_key))

    def show_provider(self, provider):
        self._provider = provider
        self.status_bar.set_provider(provider)
        self.status_bar.set_models(self._models.get(provider.id, []), self.config.get(provider.model_key))
        self.status_bar.set_effort(self.config.get(provider.effort_key), None)
