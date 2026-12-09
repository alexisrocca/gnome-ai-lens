"""Ventana principal: une la sesión de Claude Code con el chat y el historial.

Cada evento de la sesión hace dos cosas: actualiza la vista y se guarda en la
conversación actual (history.Conversation), para poder reabrirla después.
"""

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from ..claude import ClaudeSession, is_missing_session
from ..config import claude_bin
from ..history import conversation_title
from ..images import image_block, image_png
from ..prompts import DEFAULT_QUESTION, capture_label, transcript_block
from ..tools import clip, tool_result_text
from .chat_view import ChatView, widget_for_item
from .composer import Composer
from .history_panel import HistoryPanel
from .widgets import AssistantMessage, PermissionCard, ToolRow


class LensWindow(Adw.ApplicationWindow):
    def __init__(self, app, config, config_path, history):
        super().__init__(application=app, title='Claude Lens', default_width=500,
                         default_height=720, hide_on_close=True)
        self.config = config
        self.config_path = config_path
        self.history = history
        self.session = ClaudeSession(config, self._on_event)
        self.conversation = history.new()
        self.busy = False
        self._interrupted = False
        self._current = None          # AssistantMessage que está llegando
        self._tools = {}              # tool_use_id -> (ToolRow, item guardado)
        self._cards = {}              # request_id -> PermissionCard
        self._last_content = None     # último mensaje enviado (para reintentar)
        self._needs_transcript = False

        self.chat = ChatView()
        self.composer = Composer()
        self.composer.connect('submit', lambda c, prompt: self.send(prompt))
        self.composer.connect('stop', lambda c: self.interrupt())
        self.history_panel = HistoryPanel()
        self.history_panel.connect('open', lambda p, conv: self.open_conversation(conv))
        self.history_panel.connect('delete', lambda p, conv: self.delete_conversation(conv))
        self.history_panel.set_conversations(history.load_all())
        self._build()

    def _build(self):
        header = Adw.HeaderBar()
        self._title = Adw.WindowTitle(title='Claude Lens')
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
        view.add_bottom_bar(self.composer)

        # En ventanas angostas el historial se superpone al chat.
        self._split = Adw.OverlaySplitView(sidebar=self.history_panel, content=view,
                                           min_sidebar_width=220, max_sidebar_width=300)
        self._split.bind_property('show-sidebar', sidebar_button, 'active',
                                  GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        self._split.connect('notify::collapsed',
                            lambda split, _p: split.set_show_sidebar(not split.get_collapsed()))
        self.set_content(self._split)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 640sp'))
        narrow.add_setter(self._split, 'collapsed', True)
        self.add_breakpoint(narrow)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect('drop', self._on_drop)
        self.add_controller(drop)
        shortcuts = Gtk.ShortcutController()
        shortcuts.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string('Escape'),
            Gtk.CallbackAction.new(lambda *a: self.set_visible(False) or True)))
        self.add_controller(shortcuts)

    # --- acciones públicas

    def focus_input(self):
        self.composer.focus()

    def add_attachment(self, path, source=''):
        self.composer.add_attachment(path, source)

    def toggle_history(self):
        self._split.set_show_sidebar(not self._split.get_show_sidebar())

    def send(self, prompt=''):
        """Mandar lo que hay en la redacción (más el pedido de una acción rápida)."""
        if self.busy:
            return
        taken = self.composer.take(prompt)
        if taken is None:
            return
        text, attachments = taken
        conv = self.conversation

        content, images = [], []
        try:
            for path, source in attachments:
                png = image_png(path, self.config['max_image_side'])
                images.append({'file': conv.save_image(png), 'source': source})
                content += [{'type': 'text', 'text': capture_label(source)}, image_block(png)]
        except (GLib.Error, OSError) as error:
            self._push({'kind': 'error', 'text': f'No se pudo leer la captura: {error}'})
            return
        content.append({'type': 'text', 'text': text or DEFAULT_QUESTION})
        if self._needs_transcript and conv.items:
            content.insert(0, transcript_block(conv.transcript()))
        self._needs_transcript = False

        if not conv.items:
            conv.title = conversation_title(text, attachments)
        self._push({'kind': 'user', 'text': text, 'images': images})
        self._touch_history()
        self._last_content = content
        self.chat.follow()
        self._set_busy(True, 'Pensando…')
        self._send_content(content)

    def interrupt(self):
        self._interrupted = True
        self.session.interrupt()
        self._status('Deteniendo…')

    def new_conversation(self):
        self._clear()
        self.conversation = self.history.new()
        self.session.reset()
        self._needs_transcript = False
        self._title.set_title('Claude Lens')
        self.history_panel.unselect()
        self.focus_input()

    def open_conversation(self, conversation):
        if self._split.get_collapsed():
            self._split.set_show_sidebar(False)
        if conversation is self.conversation:
            return
        self._clear()
        self.conversation = conversation
        self.session.reset(conversation.session_id, conversation.workdir)
        # Si nunca llegó a tener sesión de Claude Code, el contexto va por transcripción.
        self._needs_transcript = not conversation.session_id
        self.chat.show_items(conversation.items, conversation.media_dir)
        self._title.set_title(conversation.title or 'Claude Lens')
        self.history_panel.select(conversation)
        self.focus_input()

    def delete_conversation(self, conversation):
        if conversation is self.conversation:
            self.new_conversation()
        conversation.delete()
        self.history_panel.remove(conversation)

    def reload_history(self):
        """Después de borrar todo el historial desde Preferencias."""
        self.new_conversation()
        self.history_panel.set_conversations(self.history.load_all())

    # --- internos

    def _clear(self):
        """Cerrar lo que estaba en curso (guardándolo) y vaciar la vista."""
        self._finish_text()
        self.session.stop()
        self._set_busy(False)
        self._tools.clear()
        self._cards.clear()
        self._last_content = None
        self.chat.clear()

    def _send_content(self, content):
        try:
            self.session.send(content)
        except OSError as error:
            self._set_busy(False)
            self._push({'kind': 'error',
                        'text': f'No se pudo iniciar Claude Code ({claude_bin()}): {error}'})

    def _push(self, item):
        """Guardar un elemento en la conversación y mostrarlo."""
        self.conversation.add(item)
        self.chat.add(widget_for_item(item, self.conversation.media_dir))

    def _touch_history(self):
        self.history_panel.touch(self.conversation)
        self._title.set_title(self.conversation.title or 'Claude Lens')

    def _set_busy(self, busy, status=None):
        self.busy = busy
        self.composer.set_busy(busy)
        if not busy:
            self._interrupted = False
        self._status(status)

    def _status(self, text):
        """Qué está haciendo Claude: en el subtítulo y, si no hay otra señal en pantalla
        (texto llegando o un permiso esperando), también al final del chat."""
        self._title.set_subtitle(text or '')
        quiet = (self.busy and self._current is None and not self._cards
                 and not any(row.running for row, _ in self._tools.values()))
        self.chat.set_status(text if quiet else None)

    def _finish_text(self):
        if self._current:
            self._current.finish()
            if self._current.text.strip():
                self.conversation.add({'kind': 'assistant', 'text': self._current.text})
            self._current = None

    def _on_drop(self, _target, value, _x, _y):
        for file in value.get_files():
            path = file.get_path()
            if path and Gio.content_type_guess(path, None)[0].startswith('image/'):
                self.add_attachment(path, file.get_basename())
        return True

    # --- eventos de Claude Code

    def _on_event(self, event):
        if event.get('parent_tool_use_id'):
            return  # mensajes de subagentes: solo mostramos el hilo principal
        handler = {
            'system': self._on_system,
            'stream_event': lambda e: self._on_stream(e['event']),
            'assistant': self._on_assistant,
            'user': self._on_tool_results,
            'control_request': self._on_control,
            'control_cancel_request': self._on_control_cancel,
            'result': self._on_result,
            '_exit': self._on_exit,
        }.get(event.get('type'))
        if handler:
            handler(event)

    def _on_system(self, event):
        conv = self.conversation
        if event.get('subtype') == 'init' and event.get('session_id') \
                and conv.session_id != event['session_id']:
            conv.session_id = event['session_id']
            conv.workdir = self.session.current_workdir
            conv.save(touch=False)

    def _on_stream(self, ev):
        etype = ev.get('type')
        if etype == 'content_block_start':
            block = ev.get('content_block', {})
            if block.get('type') == 'text':
                self._current = AssistantMessage()
                self.chat.add(self._current)
                self._status('Escribiendo…')
            elif block.get('type') == 'tool_use':
                self._finish_text()
                self._status(f"Preparando {block.get('name', '')}…")
        elif etype == 'content_block_delta':
            delta = ev.get('delta', {})
            if delta.get('type') == 'text_delta' and self._current:
                self._current.append_text(delta.get('text', ''))
        elif etype == 'content_block_stop':
            self._finish_text()
            if self.busy:
                self._status('Pensando…')

    def _on_assistant(self, event):
        for block in event['message'].get('content', []):
            if block.get('type') == 'tool_use' and block['id'] not in self._tools:
                self._finish_text()
                data = block.get('input') or {}
                item = self.conversation.add({'kind': 'tool', 'name': block['name'],
                                              'input': clip(data)})
                row = ToolRow(block['name'], data)
                self._tools[block['id']] = (row, item)
                self.chat.add(row)
                self._status(f"Usando {block['name']}…")

    def _on_tool_results(self, event):
        content = event.get('message', {}).get('content')
        for block in content if isinstance(content, list) else []:
            row, item = self._tools.get(block.get('tool_use_id'), (None, None))
            if block.get('type') == 'tool_result' and row:
                output = tool_result_text(block.get('content'))
                row.done(output, block.get('is_error'))
                item.update(output=clip(output), error=bool(block.get('is_error')))
                self.conversation.save()
        if self.busy:
            self._status('Pensando…')

    def _on_control(self, event):
        request = event.get('request', {})
        request_id = event['request_id']
        if request.get('subtype') != 'can_use_tool':
            self.session.reject_control(request_id, 'No soportado por Claude Lens')
            return
        self._finish_text()
        item = self.conversation.add({'kind': 'permission', 'verdict': None, 'request': clip({
            k: request.get(k) for k in ('tool_name', 'display_name', 'input', 'description')})})

        def answered(card, allow, rules):
            self._cards.pop(request_id, None)
            self.session.answer_permission(request_id, allow, request.get('input') or {}, rules)
            self._status('Pensando…' if allow else 'Continuando…')

        def closed(verdict):
            item['verdict'] = verdict
            self.conversation.save()

        card = PermissionCard(request, answered, closed)
        self._cards[request_id] = card
        self.chat.follow()
        self.chat.add(card)
        self._status('Esperando tu permiso')
        self.get_application().notify_if_hidden(
            'Claude necesita permiso',
            f"Quiere usar {request.get('display_name') or request.get('tool_name')}.")

    def _on_control_cancel(self, event):
        card = self._cards.pop(event.get('request_id'), None)
        if card:
            card.close('Cancelado')

    def _on_result(self, event):
        self._finish_text()
        for card in list(self._cards.values()):
            card.close('Sin respuesta')
        self._cards.clear()
        failed = event.get('is_error') or event.get('subtype') != 'success'
        detail = str(event.get('result') or ', '.join(event.get('errors') or [])
                     or event.get('subtype'))
        if failed and self._resume_failed(detail):
            return
        if self._interrupted:
            self._push({'kind': 'note', 'text': 'Detenido.'})
        elif failed:
            self._push({'kind': 'error', 'text': detail})
        self._set_busy(False)
        self._touch_history()
        last = self.chat.last()
        summary = last.text.strip()[:160] if isinstance(last, AssistantMessage) else ''
        self.get_application().notify_if_hidden('Claude respondió', summary or 'Listo.')

    def _on_exit(self, event):
        self._finish_text()
        self.session.proc = None
        stderr = event.get('stderr', '').strip()
        if self._resume_failed(stderr):
            return
        if self.busy:
            self._push({'kind': 'error', 'text': 'Claude Code se cerró'
                        + (f':\n{stderr}' if stderr else f" (código {event.get('code')}).")})
            self._set_busy(False)

    def _resume_failed(self, message):
        """Si la sesión de Claude Code ya no existe (borrada, o de otra carpeta), seguir en
        una nueva pasándole la transcripción guardada. Devuelve True si era ese el problema."""
        if not is_missing_session(message) or not self.session.session_id:
            return False
        self.session.reset(None, self.session.workdir)
        self.conversation.session_id = None
        if self.busy and self._last_content:
            self._push({'kind': 'note', 'text': 'No encontré la sesión original de Claude '
                        'Code; sigo con el texto guardado (sin las capturas anteriores).'})
            users = [i for i, it in enumerate(self.conversation.items) if it.get('kind') == 'user']
            self._send_content([transcript_block(self.conversation.transcript(upto=users[-1]))]
                               + self._last_content)
        else:
            self._needs_transcript = True
        return True
