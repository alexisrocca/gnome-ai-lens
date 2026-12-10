"""Main window: builds the interface and displays what the controller tells it.

The conversation logic (messages, Claude Code events, history) lives in
conversation.ConversationController; this class implements ConversationView.
"""

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from ..config import save_config
from ..conversation import Conversation, ConversationController, History
from .chat_view import ChatView, widget_for_item
from .composer import Composer, clean_pasted
from .history_panel import HistoryPanel
from .status_bar import StatusBar
from .widgets import AssistantMessage, PermissionCard, StepRow
from .window_picker import WindowPicker

APP_TITLE = 'GNOME AI Lens'
MIN_WIDTH, MIN_HEIGHT = 360, 420
CONTENT_WIDTH = 760   # the chat column, the composer and the status bar line up
COMPACT_WIDTH = 480   # below this, the status bar shortens its labels
SHORT_HEIGHT = 560    # below this, the composer grows less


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
        self._tools: dict[str, StepRow] = {}
        self._cards: dict[str, PermissionCard] = {}

        self.chat = ChatView()
        self.window_picker = WindowPicker()
        self.window_picker.connect('refresh', lambda p: app.list_windows(self._on_windows))
        self.window_picker.connect('picked', lambda p, value: app.attach_window(value))
        self.composer = Composer(self.window_picker)
        self.composer.connect('submit', lambda c, prompt: self.send(prompt))
        self.composer.connect('stop', lambda c: self.controller.interrupt())
        self.composer.last_message = self._last_message
        self.status_bar = StatusBar()
        self.status_bar.connect('provider-changed', lambda b, provider: self.set_provider(provider))
        self.status_bar.connect('effort-changed', lambda b, effort: self.set_effort(effort or None))
        self._provider = None  # the current conversation's agent (set by the controller)
        self.history_panel = HistoryPanel()
        self.history_panel.connect('open', lambda p, conv: self.open_conversation(conv))
        self.history_panel.connect('delete', lambda p, conv: self.delete_conversation(conv))
        self.history_panel.set_conversations(history.load_all())
        self._build()
        self.controller = ConversationController(config, history, self)
        self.connect('notify::visible', lambda w, _p: w.get_visible() or w.remember_size())
        clean_pasted()

    def _build(self):
        header = Adw.HeaderBar()
        self._title = Adw.WindowTitle(title=APP_TITLE)
        header.set_title_widget(self._title)
        sidebar_button = Gtk.ToggleButton(icon_name='sidebar-show-symbolic',
                                          tooltip_text='Historial (F9)')
        header.pack_start(sidebar_button)
        header.pack_start(Gtk.Button(icon_name='list-add-symbolic', action_name='app.new',
                                     tooltip_text='Nueva conversación (Ctrl+N)'))
        menu = Gio.Menu()
        menu.append('Nueva conversación', 'app.new')
        menu.append('Historial', 'app.history')
        menu.append('Preferencias', 'app.preferences')
        menu.append('Salir', 'app.quit')
        header.pack_end(Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu,
                                       tooltip_text='Menú'))

        view = Adw.ToolbarView(content=self.chat)
        view.add_top_bar(header)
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
        self._toasts = Adw.ToastOverlay(child=self._split)
        self.set_content(self._toasts)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 640sp'))
        narrow.add_setter(self._split, 'collapsed', True)
        self.add_breakpoint(narrow)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect('drop', self._on_drop)
        self.add_controller(drop)
        edit = Gio.SimpleAction.new('edit-message', GLib.VariantType.new('s'))
        edit.connect('activate', lambda a, text: self.composer.set_text(text.get_string()))
        self.add_action(edit)
        shortcuts = Gtk.ShortcutController()
        shortcuts.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string('Escape'),
            Gtk.CallbackAction.new(lambda *a: self.set_visible(False) or True)))
        self.add_controller(shortcuts)

    # --- actions (used by the app, shortcuts and panels)

    @property
    def conversation(self) -> Conversation:
        return self.controller.conversation

    @property
    def busy(self) -> bool:
        return self.controller.busy

    def focus_input(self):
        self.composer.focus()

    def remember_size(self):
        """Store the window size for the next start (not while maximized)."""
        if self.is_maximized() or self.is_fullscreen():
            return
        width, height = self.get_default_size()
        if (width, height) == (self.config.get('window_width'), self.config.get('window_height')):
            return
        self.config.update(window_width=width, window_height=height)
        save_config(self.config, self.config_path)

    def _last_message(self):
        """The last text the user sent in this conversation (for ↑ in the composer)."""
        for item in reversed(self.conversation.items):
            if item.get('kind') == 'user' and item.get('text'):
                return item['text']
        return None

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
        """Send the composer's content (plus a quick action's request)."""
        if self.controller.busy:
            return
        taken = self.composer.take(prompt)
        if taken:
            self.controller.send(*taken)

    def set_provider(self, provider_id):
        """Switch the agent for new conversations (and begin one if needed)."""
        if not self.controller.set_provider(provider_id):
            self.status_bar.set_provider(self._provider)  # busy: undo the menu's choice
            self.show_message('Esperá a que termine la respuesta para cambiar de asistente.')
            return
        save_config(self.config, self.config_path)
        self.focus_input()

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

    def delete_conversation(self, conversation):
        self.controller.delete_conversation(conversation)
        self.history_panel.remove(conversation)

    def reload_history(self):
        """After the whole history was deleted from Preferences."""
        self.controller.new_conversation()
        self.history_panel.set_conversations(self.history.load_all())

    def _on_drop(self, _target, value, _x, _y):
        for file in value.get_files():
            path = file.get_path()
            if path and Gio.content_type_guess(path, None)[0].startswith('image/'):
                self.add_attachment(path, file.get_basename())
        return True

    # --- ConversationView

    def show_conversation(self, conversation):
        self._reply = None
        self._tools.clear()
        self._cards.clear()
        self.chat.show_items(conversation.items, conversation.media_dir)
        self._title.set_title(conversation.title or APP_TITLE)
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

    def end_reply(self):
        if self._reply:
            self._reply.finish()
            self._reply = None

    def add_tool(self, tool_id, name, tool_input):
        self._tools[tool_id] = row = StepRow(name, tool_input)
        self.chat.add(row)

    def finish_tool(self, tool_id, output, error):
        row = self._tools.pop(tool_id, None)
        if row:
            row.done(output, error)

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

    def conversation_changed(self, conversation):
        self.history_panel.touch(conversation)
        self._title.set_title(conversation.title or APP_TITLE)

    def notify(self, title, body):
        self.get_application().notify_if_hidden(title, body)

    def show_context(self, usage):
        self.status_bar.set_context(usage)

    def show_limits(self, limits):
        self.status_bar.set_limits(limits)

    def show_effort(self, effort):
        self.status_bar.set_effort(self.config.get(self._provider.effort_key), effort)

    def show_provider(self, provider):
        self._provider = provider
        self.status_bar.set_provider(provider)
        self.status_bar.set_effort(self.config.get(provider.effort_key), None)
