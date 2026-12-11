"""Compose area: attached captures, quick actions, text and send/stop."""

import time
from pathlib import Path

from gi.repository import Gdk, GLib, GObject, Gtk, Pango

from ..claude.prompts import QUICK_ACTIONS
from .commands import match_commands, slash_query
from .spelling import input_view
from .widgets import Attachment

PASTED_DIR = Path(GLib.get_user_cache_dir()) / 'gnome-ai-lens' / 'pasted'
PASTED_KEEP = 7 * 24 * 3600  # pasted images and texts older than this are removed
# Pasted text longer than this becomes an attachment instead of filling the box.
PASTE_CHARS = 2000
PASTE_LINES = 40


def clean_pasted(now=None):
    """Remove old pasted images and texts (images were copied into the history)."""
    now = time.time() if now is None else now
    for path in PASTED_DIR.glob('*'):
        try:
            if now - path.stat().st_mtime > PASTED_KEEP:
                path.unlink()
        except OSError:
            pass


def is_long_paste(text):
    return len(text) > PASTE_CHARS or text.count('\n') >= PASTE_LINES


class Composer(Gtk.Box):
    """Signals: submit(request) on send (request = '' or a quick action's), also while
    the agent is busy (the window queues it); stop(); empty-enter() when Enter is pressed
    with nothing written; send-now() and unqueue() from the queued message bar.

    sent_messages: callable returning the texts the user sent, oldest first (for ↑/↓).
    """

    __gsignals__ = {
        'submit': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        'stop': (GObject.SignalFlags.RUN_FIRST, None, ()),
        'empty-enter': (GObject.SignalFlags.RUN_FIRST, None, ()),
        'send-now': (GObject.SignalFlags.RUN_FIRST, None, ()),
        'unqueue': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    PLACEHOLDER = 'Preguntá algo…'
    PLACEHOLDER_SHOT = '¿Qué querés saber de la captura?'
    MAX_HEIGHT = 200      # the text grows up to this height, then scrolls
    MAX_HEIGHT_SHORT = 88  # in short windows

    def __init__(self, window_picker: Gtk.Popover):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12,
                         margin_end=12, margin_bottom=4, margin_top=6)
        self.busy = False
        self.sent_messages = list
        self._recall = None  # index in sent_messages() of the message shown by ↑/↓

        self._attachments = Gtk.Box(spacing=8)
        self._attach_scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                   propagate_natural_height=True,
                                                   child=self._attachments, visible=False)
        self._quick = Gtk.Box(spacing=6)
        for label, prompt in QUICK_ACTIONS:
            button = Gtk.Button(label=label, css_classes=['pill', 'small-pill'])
            button.connect('clicked', lambda b, p=prompt: self.emit('submit', p))
            self._quick.append(button)
        self._quick_scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                  propagate_natural_height=True,
                                                  child=self._quick, visible=False)

        self.input_view, self._spelling = input_view(
            wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=8,
            bottom_margin=6, left_margin=10, right_margin=10)
        self.input_view.update_property([Gtk.AccessibleProperty.LABEL], ['Mensaje'])
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self._on_key)
        self.input_view.add_controller(keys)
        self.input_view.connect('paste-clipboard', self._on_paste)
        self._placeholder = Gtk.Label(label=self.PLACEHOLDER, xalign=0, can_target=False,
                                      valign=Gtk.Align.START, margin_top=8, margin_start=10,
                                      ellipsize=Pango.EllipsizeMode.END,
                                      css_classes=['dim-label'])
        self.input_view.get_buffer().connect('changed', lambda b: self._on_changed())
        # EXTERNAL: scrolls without reserving height for a scrollbar.
        self.input_scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                                 propagate_natural_height=True,
                                                 max_content_height=self.MAX_HEIGHT,
                                                 child=self.input_view)
        # While the text fits, the box is exactly as tall as the text and never scrolled.
        self.input_scroller.get_vadjustment().connect('changed', self._on_text_height)
        self.input_view.connect('map', lambda view: self._schedule_fit())
        self._fit_pending = 0
        input_overlay = Gtk.Overlay(child=self.input_scroller, hexpand=True)
        input_overlay.add_overlay(self._placeholder)

        # One button with what can be added as context: a zone, a window, files.
        self._add_menu = Gtk.Popover(child=self._add_items(), css_classes=['menu', 'add-menu'])
        self._add = Gtk.MenuButton(icon_name='list-add-symbolic', popover=self._add_menu,
                                   tooltip_text='Agregar contexto: zona de pantalla, ventana o '
                                                'archivos',
                                   valign=Gtk.Align.END, css_classes=['flat', 'circular'])
        self._add.update_property([Gtk.AccessibleProperty.LABEL], ['Agregar contexto'])
        self._capture = Gtk.Button(icon_name='find-location-symbolic', action_name='app.capture',
                                   tooltip_text='Marcar zona de pantalla',
                                   valign=Gtk.Align.END, css_classes=['flat', 'circular'])
        self._window_picker = window_picker
        self._send = Gtk.Button(valign=Gtk.Align.END, css_classes=['circular'])
        self._send.connect('clicked',
                           lambda b: self.emit('stop') if self.busy else self.emit('submit', ''))

        # The text on top, the whole width; under it, what can be added, a hint (with the
        # box empty: '/' shows the commands) and send.
        self._hint = Gtk.Box(spacing=6, hexpand=True, halign=Gtk.Align.END,
                             valign=Gtk.Align.CENTER, css_classes=['caption', 'composer-hint'])
        self._hint.append(Gtk.Label(label='/', css_classes=['key-hint']))
        self._hint.append(Gtk.Label(label='acciones', ellipsize=Pango.EllipsizeMode.END))
        actions = Gtk.Box(spacing=6, css_classes=['composer-actions'])
        for child in (self._add, self._capture, self._hint, self._send):
            actions.append(child)
        self._row = row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['composer'])
        row.append(input_overlay)
        row.append(actions)
        window_picker.set_parent(row)
        click = Gtk.GestureClick()  # the padding around the text also focuses it
        click.connect('released', lambda *a: self.focus())
        row.add_controller(click)

        # '/' at the start: the commands that match, above the box.
        self._commands = []
        self._command_list = Gtk.ListBox(css_classes=['command-list'],
                                         selection_mode=Gtk.SelectionMode.BROWSE)
        self._command_list.connect('row-activated', lambda _list, row: self.run_command(row.get_index()))
        self._command_popover = Gtk.Popover(child=self._command_list, autohide=False,
                                            has_arrow=False, position=Gtk.PositionType.TOP,
                                            halign=Gtk.Align.START,
                                            css_classes=['command-popover'])
        self._command_popover.set_parent(row)

        # A message written while the agent was busy: it goes as soon as the reply ends.
        self._queued_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        send_now = Gtk.Button(label='Enviar ahora', valign=Gtk.Align.CENTER,
                              tooltip_text='Detener la respuesta y enviar este mensaje',
                              css_classes=['flat', 'small-pill'])
        send_now.connect('clicked', lambda b: self.emit('send-now'))
        unqueue = Gtk.Button(icon_name='document-edit-symbolic', valign=Gtk.Align.CENTER,
                             tooltip_text='No enviarlo: devolverlo al cuadro de texto',
                             css_classes=['flat', 'circular'])
        unqueue.connect('clicked', lambda b: self.emit('unqueue'))
        queued = Gtk.Box(spacing=6, css_classes=['queued'])
        queued.append(Gtk.Image(icon_name='mail-send-symbolic', css_classes=['dim-label']))
        queued.append(self._queued_label)
        queued.append(send_now)
        queued.append(unqueue)
        self._queued = Gtk.Revealer(child=queued, transition_duration=150)

        self.append(self._queued)
        self.append(self._attach_scroller)
        self.append(self._quick_scroller)
        self.append(row)
        self.set_busy(False)

    @property
    def text(self):
        buffer = self.input_view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    def set_text(self, text):
        self._replace(text)
        self._recall = None
        self.focus()

    def _replace(self, text):
        """Put text in the box, cursor at the end (set_text is not undoable)."""
        buffer = self.input_view.get_buffer()
        buffer.set_text(text)
        buffer.place_cursor(buffer.get_end_iter())

    @property
    def has_attachments(self):
        return self._attachments.get_first_child() is not None

    @property
    def attachments(self):
        child, found = self._attachments.get_first_child(), []
        while child:
            found.append(child)
            child = child.get_next_sibling()
        return found

    def focus(self):
        self.input_view.grab_focus()

    def add_attachment(self, path, source=''):
        self._attachments.append(Attachment(path, source, self._remove_attachment))
        self._sync()

    def take(self, prompt=''):
        """(text, [(path, source)]) to send, clearing the composer; None if there is nothing."""
        typed = self.text.strip()
        text = '\n\n'.join(t for t in (prompt, typed) if t)
        if not text and not self.has_attachments:
            return None
        attachments = []
        for child in self.attachments:
            attachments.append((child.path, child.source))
            self._attachments.remove(child)
        # What was sent does not come back with Ctrl+Z (set_text is not undoable; ↑ does).
        self.input_view.get_buffer().set_text('')
        self._recall = None
        self._sync()
        return text, attachments

    def show_queued(self, text):
        """Show the message waiting to be sent (None: there is none)."""
        if text is not None:
            first = text.strip().split('\n', 1)[0] or 'Adjuntos'
            self._queued_label.set_markup(f'<b>En cola:</b> {GLib.markup_escape_text(first)}')
            self._queued_label.set_tooltip_text('Se envía cuando termine la respuesta')
        self._queued.set_reveal_child(text is not None)

    @property
    def queued_visible(self):
        return self._queued.get_reveal_child()

    def set_busy(self, busy):
        self.busy = busy
        self._send.set_icon_name('media-playback-stop-symbolic' if busy else 'go-up-symbolic')
        self._send.set_tooltip_text(
            'Detener la respuesta\nLo que escriba ahora sale cuando termine (Enter)' if busy
            else 'Enviar (Enter)\nNueva línea: Mayús+Enter')
        self._send.set_css_classes(['circular', 'send-button',
                                    'destructive-action' if busy else 'suggested-action'])
        self._sync()

    # --- adding context

    def _add_items(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add_items = {}
        for key, icon, label, accel, callback in [
                ('zone', 'find-location-symbolic', 'Marcar zona de pantalla', 'Ctrl+Mayús+A',
                 lambda: self.activate_action('app.capture', None)),
                ('window', 'focus-windows-symbolic', 'Una ventana o la pantalla…', '',
                 self.show_window_picker),
                ('files', 'mail-attachment-symbolic', 'Archivos…', '', self.choose_files)]:
            content = Gtk.Box(spacing=12)
            content.append(Gtk.Image(icon_name=icon))
            content.append(Gtk.Label(label=label, xalign=0, hexpand=True))
            if accel:
                content.append(Gtk.Label(label=accel, css_classes=['dim-label', 'caption']))
            button = Gtk.Button(child=content, css_classes=['flat', 'add-item'])
            button.connect('clicked', self._on_add_item, callback)
            box.append(button)
            self.add_items[key] = button
        return box

    def _on_add_item(self, _button, callback):
        self._add_menu.popdown()
        GLib.idle_add(lambda: callback() and False)  # once the menu has closed

    def show_window_picker(self):
        """The list of windows, above the button that opened it."""
        found, bounds = self._add.compute_bounds(self._row)
        if found:
            rectangle = Gdk.Rectangle()
            rectangle.x, rectangle.y = int(bounds.get_x()), int(bounds.get_y())
            rectangle.width, rectangle.height = int(bounds.get_width()), int(bounds.get_height())
            self._window_picker.set_pointing_to(rectangle)
        self._window_picker.popup()

    # --- slash commands

    @property
    def commands_visible(self):
        return self._command_popover.get_visible()

    @property
    def command_names(self):
        return [command.name for command in self._commands]

    def run_command(self, index=None):
        """Run the selected command (or the one at index)."""
        if index is None:
            row = self._command_list.get_selected_row()
            index = row.get_index() if row else 0
        if not 0 <= index < len(self._commands):
            return
        command = self._commands[index]
        self._hide_commands()
        if command.prompt:
            self.set_text(command.prompt + ' ')
        else:
            self._replace('')
            self.activate_action(command.action, None)

    def _update_commands(self):
        query = slash_query(self.text)
        commands = match_commands(query) if query is not None else []
        if not commands:
            self._hide_commands()
            return
        if commands != self._commands:
            self._commands = commands
            self._command_list.remove_all()
            for command in commands:
                self._command_list.append(self._command_row(command))
        self._command_list.select_row(self._command_list.get_row_at_index(0))
        width = self._row.get_width()
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = 0, 0, max(width, 1), 1
        self._command_popover.set_pointing_to(rectangle)
        self._command_popover.set_size_request(min(max(width, 200), 380), -1)
        self._command_popover.popup()

    def _hide_commands(self):
        self._commands = []
        self._command_popover.popdown()

    @staticmethod
    def _command_row(command):
        box = Gtk.Box(spacing=10, margin_top=4, margin_bottom=4, margin_start=4, margin_end=4)
        box.append(Gtk.Label(label=f'/{command.name}', xalign=0, width_chars=9,
                             css_classes=['monospace', 'command-name']))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        texts.append(Gtk.Label(label=command.title, xalign=0, css_classes=['heading']))
        texts.append(Gtk.Label(label=command.description, xalign=0, max_width_chars=34,
                               ellipsize=Pango.EllipsizeMode.END, tooltip_text=command.description,
                               css_classes=['caption', 'dim-label']))
        box.append(texts)
        return Gtk.ListBoxRow(child=box, focusable=False)

    def _move_command(self, step):
        row = self._command_list.get_selected_row()
        index = (row.get_index() if row else -1) + step
        target = self._command_list.get_row_at_index(index % len(self._commands))
        self._command_list.select_row(target)

    # --- typing

    def _remove_attachment(self, widget):
        self._attachments.remove(widget)
        self._sync()

    def _on_changed(self):
        self._sync()
        self._update_commands()
        self._schedule_fit()

    def _schedule_fit(self):
        if not self._fit_pending:
            self._fit_pending = GLib.idle_add(self._fit_text)

    def _on_text_height(self, adjustment):
        """The text's laid-out height changed. If the box is not as tall as the text
        (up to its maximum), it kept a stale size: measure it again."""
        text, box = adjustment.get_upper(), adjustment.get_page_size()
        wanted = min(text, self.input_scroller.get_max_content_height())
        if abs(box - wanted) > 1:
            self._schedule_fit()
        self._keep_top()

    def _fit_text(self):
        """GtkTextView knows the height of its lines only after laying them out, and
        does not always ask to be measured again then: without this, the box keeps a
        stale height (the first line cut at the top, or space left under the text)."""
        self._fit_pending = 0
        self.input_view.queue_resize()
        self._keep_top()
        return GLib.SOURCE_REMOVE

    def _keep_top(self):
        adjustment = self.input_scroller.get_vadjustment()
        if adjustment.get_upper() <= adjustment.get_page_size() + 1 and adjustment.get_value():
            adjustment.set_value(0)

    def _sync(self):
        has = self.has_attachments
        self._attach_scroller.set_visible(has)
        self._quick_scroller.set_visible(has)
        self._placeholder.set_label(self.PLACEHOLDER_SHOT if has else self.PLACEHOLDER)
        empty = self.input_view.get_buffer().get_char_count() == 0
        self._placeholder.set_visible(empty)
        self._hint.set_child_visible(empty and not has)
        # Nothing to send: the button is dimmed (stopping is always possible).
        self._send.set_sensitive(self.busy or has or bool(self.text.strip()))

    def _on_key(self, _controller, keyval, _keycode, state):
        enter = keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter)
        if self.commands_visible:
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self._move_command(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if enter or keyval == Gdk.KEY_Tab:
                self.run_command()
                return True
            if keyval == Gdk.KEY_Escape:
                self._hide_commands()
                return True
        if enter and not state & Gdk.ModifierType.SHIFT_MASK:
            if self.text.strip() or self.has_attachments:
                self.emit('submit', '')
            else:
                self.emit('empty-enter')
            return True
        if keyval in (Gdk.KEY_Up, Gdk.KEY_Down) and not state & Gdk.ModifierType.SHIFT_MASK:
            return self._browse(-1 if keyval == Gdk.KEY_Up else 1)
        return False

    def _browse(self, step):
        """↑/↓ go through the messages sent, like a shell: only with the box empty or
        showing one of them unchanged, and with the cursor on its first (↑) or last
        (↓) line, so moving inside a long message still works."""
        messages = self.sent_messages()
        text = self.text
        recalling = (self._recall is not None and self._recall < len(messages)
                     and text == messages[self._recall])
        if not messages or not (recalling or (not text and step < 0)):
            return False
        buffer = self.input_view.get_buffer()
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        line = cursor.get_line()
        if (step < 0 and line > 0) or (step > 0 and line < buffer.get_line_count() - 1):
            return False
        index = (self._recall if recalling else len(messages)) + step
        if index < 0:
            return True  # already at the first one
        if index >= len(messages):
            self._replace('')
            self._recall = None
            return True
        self._replace(messages[index])
        self._recall = index
        return True

    # --- adding files

    def choose_files(self):
        dialog = Gtk.FileDialog(title='Adjuntar archivos')

        def chosen(_dialog, result):
            try:
                files = dialog.open_multiple_finish(result)
            except GLib.Error:
                return  # cancelled
            for index in range(files.get_n_items()):
                file = files.get_item(index)
                if file.get_path():
                    self.add_attachment(file.get_path(), file.get_basename())
            self.focus()

        dialog.open_multiple(self.get_root(), None, chosen)

    def _on_paste(self, view):
        """Files copied in the file manager and images (a screenshot, an image copied
        in the browser) are attached; long text becomes an attachment too."""
        clipboard = view.get_clipboard()
        formats = clipboard.get_formats()
        if formats.contain_gtype(Gdk.FileList.__gtype__):
            GObject.signal_stop_emission_by_name(view, 'paste-clipboard')
            clipboard.read_value_async(Gdk.FileList.__gtype__, GLib.PRIORITY_DEFAULT, None,
                                       self._pasted_files)
        elif formats.contain_gtype(Gdk.Texture.__gtype__):
            GObject.signal_stop_emission_by_name(view, 'paste-clipboard')
            clipboard.read_texture_async(None, self._pasted_image)
        elif formats.contain_gtype(GObject.TYPE_STRING):
            GObject.signal_stop_emission_by_name(view, 'paste-clipboard')
            clipboard.read_text_async(None, self._pasted_text)

    def _pasted_files(self, clipboard, result):
        try:
            files = clipboard.read_value_finish(result).get_files()
        except (GLib.Error, AttributeError):
            files = []
        local = [file for file in files if file.get_path()]
        if not local:  # e.g. a web address: paste it as text
            clipboard.read_text_async(None, self._pasted_text)
            return
        for file in local:
            self.add_attachment(file.get_path(), file.get_basename())

    def _pasted_image(self, clipboard, result):
        try:
            texture = clipboard.read_texture_finish(result)
        except GLib.Error:
            return
        if texture is None:
            return
        PASTED_DIR.mkdir(parents=True, exist_ok=True)
        path = PASTED_DIR / f'{time.time_ns()}.png'
        texture.save_to_png(str(path))
        self.add_attachment(str(path), 'Imagen pegada')

    def _pasted_text(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:
            return
        if text:
            self.paste_text(text)

    def paste_text(self, text):
        """Insert pasted text at the cursor; a long one is attached as a file."""
        text = text.replace('\r\n', '\n')
        if is_long_paste(text):
            PASTED_DIR.mkdir(parents=True, exist_ok=True)
            path = PASTED_DIR / f'{time.time_ns()}.txt'
            path.write_text(text, encoding='utf-8')
            lines = text.count('\n') + 1
            self.add_attachment(str(path), f'Texto pegado · {lines} líneas')
            return
        buffer = self.input_view.get_buffer()
        buffer.begin_user_action()
        buffer.delete_selection(True, True)
        buffer.insert_interactive_at_cursor(text, -1, True)
        buffer.end_user_action()
        self.input_view.scroll_mark_onscreen(buffer.get_insert())
