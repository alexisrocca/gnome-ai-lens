"""The ongoing conversation: connects the agent's session, the history and the view.

The controller knows nothing about widgets. It builds outgoing messages, interprets
Claude Code events (the Codex session translates its own into them), stores
everything in the conversation (history.Conversation) and tells the view what to
display through ConversationView. This keeps all the logic testable without a
display (tests/test_controller.py).

Each conversation belongs to one agent (providers.py): opening it switches to that
agent's session.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from gi.repository import GLib

from ..claude import ClaudeSession, protocol
from ..claude.prompts import DEFAULT_QUESTION, capture_label, transcript_block
from ..claude.session import EXIT_EVENT, START_EVENT
from ..claude.tools import clip, tool_result_images, tool_result_text, tool_title
from ..claude.usage import ContextUsage, UsageLimit, applied_effort, parse_context, parse_limits
from ..desktop.images import file_block, image_png, is_image
from . import providers
from .history import Conversation, History, conversation_title
from .providers import Provider
from .titles import Namer, suggest

log = logging.getLogger(__name__)

Attachment = tuple[str, str]  # (capture path, app or window it comes from)
SessionFactory = Callable[[Provider, dict, Callable[[dict], None]], ClaudeSession]


def start_session(provider: Provider, config: dict, on_event) -> ClaudeSession:
    return provider.session(config, on_event)


class ConversationView(Protocol):
    """What the controller needs from the user interface."""

    def show_conversation(self, conversation: Conversation) -> None:
        """Display a conversation from scratch (empty or reopened from the history)."""

    def add_item(self, item: dict) -> None:
        """Display an already stored item: user message, note or error."""

    def begin_reply(self) -> None: ...
    def append_reply(self, chunk: str) -> None: ...
    def end_reply(self, meta: dict) -> None:
        """The reply is complete; meta: {'model', 'seconds', 'time'} for its footer."""

    def begin_thinking(self) -> None: ...
    def append_thinking(self, chunk: str) -> None: ...
    def end_thinking(self, seconds: int | None = None) -> None: ...

    def add_tool(self, tool_id: str, name: str, tool_input: dict) -> None: ...
    def finish_tool(self, tool_id: str, output: str, error: bool, images: list) -> None: ...

    def ask_permission(self, request_id: str, request: dict) -> None:
        """Display a permission request; the answer comes back through answer_permission()."""

    def close_permission(self, request_id: str, verdict: str) -> None:
        """The request no longer expects an answer (cancelled, or the turn ended)."""

    def show_status(self, busy: bool, text: str | None, inline: bool) -> None:
        """What Claude is doing. inline: there is no other cue on screen (text
        arriving, a running tool or a pending permission request)."""

    def conversation_changed(self, conversation: Conversation) -> None:
        """The title or date changed: update the history."""

    def notify(self, title: str, body: str) -> None:
        """Notify about something important if the window is not visible."""

    def show_context(self, usage: ContextUsage | None) -> None:
        """How full the context window is; None while unknown (no process yet)."""

    def show_limits(self, limits: list[UsageLimit]) -> None:
        """The plan usage limits, as of the last request."""

    def show_effort(self, effort: str | None) -> None:
        """The effort level in effect; None while unknown (the model's default)."""

    def show_models(self, provider: Provider, models: list[tuple[str, str]]) -> None:
        """The models an agent offers (id, name), when it reports them."""

    def show_provider(self, provider: Provider) -> None:
        """The agent of the current conversation changed (or was set for the first time)."""


class ConversationController:
    def __init__(self, config: dict, history: History, view: ConversationView,
                 session_factory: SessionFactory = start_session, namer: Namer = suggest):
        self.config = config
        self.history = history
        self.view = view
        self._session_factory = session_factory
        self._namer = namer
        self._sessions: dict[str, ClaudeSession] = {}   # provider id -> its session
        self._limits: dict[str, list[UsageLimit]] = {}  # account-wide: kept across conversations
        self.conversation = history.new(self.default_provider.id)
        self.session = self._activate()
        self.busy = False
        self._started = 0.0  # when the current turn began (monotonic)
        self._model_names: dict[str, dict[str, str]] = {}  # provider id -> {model id: name}
        self._interrupted = False
        self._reply: str | None = None           # reply currently arriving
        self._thinking: str | None = None        # reasoning currently arriving
        self._thinking_since = 0.0               # when it began (monotonic)
        self._tools: dict[str, dict] = {}         # tool_use_id -> stored item
        self._running_tools: set[str] = set()
        self._permissions: dict[str, tuple[dict, dict]] = {}  # request_id -> (item, request)
        self._last_content: protocol.Content | None = None   # for retries
        self._needs_transcript = False            # context goes as text (no session)

    @property
    def provider(self) -> Provider:
        """The agent of the current conversation."""
        return providers.provider(self.conversation.provider)

    @property
    def default_provider(self) -> Provider:
        """The agent for new conversations."""
        return providers.provider(self.config.get('provider'))

    @property
    def limits(self) -> list[UsageLimit]:
        """The current agent's plan usage limits, as of its last report."""
        return self._limits.get(self.provider.id, [])

    # --- actions

    def send(self, text: str, attachments: Sequence[Attachment] = ()) -> bool:
        """Send a message with its captures. False if it could not be sent (busy or error)."""
        if self.busy or not (text or attachments):
            return False
        conv = self.conversation
        content: protocol.Content = []
        images, files = [], []
        try:
            for path, source in attachments:
                if not is_image(path):
                    files.append({'path': str(path), 'name': source or Path(path).name})
                    content.append(protocol.text_block(file_block(path)))
                    continue
                png = image_png(path, self.config['max_image_side'])
                images.append({'file': conv.save_image(png), 'source': source})
                content += [protocol.text_block(capture_label(source)), protocol.image_block(png)]
        except (GLib.Error, OSError) as error:
            self._push({'kind': 'error', 'text': f'No se pudo leer el adjunto: {error}'})
            return False
        content.append(protocol.text_block(text or DEFAULT_QUESTION))
        if self._needs_transcript and conv.items:
            content.insert(0, transcript_block(conv.transcript(assistant=self.provider.name)))
        self._needs_transcript = False

        if not conv.items:
            conv.title = conversation_title(text, attachments)
        item = {'kind': 'user', 'text': text, 'images': images}
        if files:
            item['files'] = files
        self._push(item)
        self.view.conversation_changed(conv)
        self._last_content = content
        self._set_busy(True, 'Pensando…')
        self._send_content(content)
        return True

    def retry(self) -> bool:
        """Send the last message again (after an error), with its captures and files.
        False if busy or there is nothing to retry."""
        users = [item for item in self.conversation.items if item.get('kind') == 'user']
        if self.busy or not users:
            return False
        last = users[-1]
        content: protocol.Content = []
        try:
            for shot in last.get('images') or []:
                png = (self.conversation.media_dir / shot['file']).read_bytes()
                content += [protocol.text_block(capture_label(shot.get('source', ''))),
                            protocol.image_block(png)]
            for file in last.get('files') or []:
                content.append(protocol.text_block(file_block(file['path'])))
        except OSError as error:
            self._push({'kind': 'error', 'text': f'No se pudo leer el adjunto: {error}'})
            return False
        content.append(protocol.text_block(last.get('text') or DEFAULT_QUESTION))
        if self._needs_transcript:
            upto = self.conversation.items.index(last)
            content.insert(0, transcript_block(
                self.conversation.transcript(upto=upto, assistant=self.provider.name)))
        self._needs_transcript = False
        self._last_content = content
        self._set_busy(True, 'Reintentando…')
        self._send_content(content)
        return True

    def set_model(self, model: str | None) -> bool:
        """Choose the current agent's model (None: its default); the agent restarts in
        the same conversation. False if it cannot change now (a reply is arriving)."""
        if self.busy:
            return False
        self.config[self.provider.model_key] = model
        self.restart_session()
        return True

    def interrupt(self) -> None:
        if self.busy:
            self._interrupted = True
            self.session.interrupt()
            self._status('Deteniendo…')

    def answer_permission(self, request_id: str, allow: bool, rules: list[dict] | None = None) -> None:
        pending = self._permissions.pop(request_id, None)
        if pending is None:
            return
        item, request = pending
        self.session.answer_permission(request_id, allow, request.get('input') or {}, rules)
        self._close_permission(request_id, item, 'Permitido' if allow else 'Denegado', notify_view=False)
        self._status('Pensando…' if allow else 'Continuando…')

    def set_effort(self, effort: str | None) -> None:
        """Change the current agent's effort level (None: the model's default). It applies
        right away if the agent is running, and to every process started afterwards."""
        self.config[self.provider.effort_key] = effort
        if not self.session.request(protocol.effort_request(effort),
                                    lambda _response: self._query_effort()):
            self.view.show_effort(effort)

    def set_provider(self, provider_id: str) -> bool:
        """Choose the agent for new conversations. A conversation keeps its agent, so if
        the current one is with another agent, a new conversation begins.
        False if it cannot change now (a reply is arriving)."""
        if self.busy:
            return False
        self.config['provider'] = providers.provider(provider_id).id
        if self.default_provider is not self.provider:
            self.new_conversation()
            self.prestart()
        return True

    def new_conversation(self) -> None:
        self._abandon()
        self.conversation = self.history.new(self.default_provider.id)
        self.session = self._activate()
        self.session.reset()
        self._needs_transcript = False
        self.view.show_conversation(self.conversation)

    def open_conversation(self, conversation: Conversation) -> None:
        if conversation is self.conversation:
            return
        self._abandon()
        self.conversation = conversation
        self.session = self._activate()
        self.session.reset(conversation.session_id, conversation.workdir)
        # If it never had a Claude Code session, the context goes as a transcript.
        self._needs_transcript = not conversation.session_id
        self.view.show_conversation(conversation)

    def delete_conversation(self, conversation: Conversation) -> None:
        if conversation is self.conversation:
            self.new_conversation()
        conversation.delete()

    def restart_session(self) -> bool:
        """Restart Claude Code (new settings) in the same conversation."""
        if self.busy:
            return False
        self.session.reset(self.conversation.session_id, self.conversation.workdir)
        return True

    def prestart(self) -> None:
        """Start the agent ahead of time so the first reply does not have to wait."""
        try:
            self.session.ensure_started()
        except OSError as error:
            log.warning('could not start %s: %s', self.provider.program, error)

    def shutdown(self) -> None:
        for session in self._sessions.values():
            session.stop()

    # --- state

    def _activate(self) -> ClaudeSession:
        """The session of the current conversation's agent (created the first time)."""
        provider = self.provider
        session = self._sessions.get(provider.id)
        if session is None:
            session = self._sessions[provider.id] = self._session_factory(
                provider, self.config, self._on_event)
        self.view.show_provider(provider)
        self.view.show_limits(self._limits.get(provider.id, []))
        return session

    def _abandon(self) -> None:
        """Leave the current conversation: store what was arriving and stop the process."""
        self._finish_reply()
        self._finish_thinking()
        self.session.stop()
        self._tools.clear()
        self._running_tools.clear()
        self._permissions.clear()
        self._last_content = None
        self._set_busy(False)
        self.view.show_context(None)

    def _set_busy(self, busy: bool, status: str | None = None) -> None:
        if busy and not self.busy:
            self._started = time.monotonic()
        self.busy = busy
        if not busy:
            self._interrupted = False
        self._status(status)

    def _status(self, text: str | None) -> None:
        inline = (self.busy and self._reply is None and not self._permissions
                  and not self._running_tools)
        self.view.show_status(self.busy, text, inline)

    def _push(self, item: dict) -> None:
        """Store an item in the conversation and display it."""
        self.conversation.add(item)
        self.view.add_item(item)

    def _send_content(self, content: protocol.Content) -> None:
        try:
            self.session.send(content)
        except OSError as error:
            provider = self.provider
            self._push({'kind': 'error', 'text':
                        f'No se pudo iniciar {provider.program} ({provider.binary()}): {error}'})
            self._set_busy(False)

    def _finish_thinking(self) -> None:
        if self._thinking is None:
            return
        text, self._thinking = self._thinking, None
        seconds = round(time.monotonic() - self._thinking_since)
        self.view.end_thinking(seconds)
        if text.strip():
            self.conversation.add({'kind': 'thinking', 'text': text, 'seconds': seconds})

    def model_name(self) -> str:
        """The model answering: its name, or the agent's name for its default model."""
        model = self.config.get(self.provider.model_key)
        if not model:
            return self.provider.name
        names = {**dict(self.provider.models), **self._model_names.get(self.provider.id, {})}
        return names.get(model, model)

    def _finish_reply(self) -> None:
        if self._reply is None:
            return
        text, self._reply = self._reply, None
        meta = {'model': self.model_name(), 'seconds': round(time.monotonic() - self._started),
                'time': round(time.time())}
        self.view.end_reply(meta)
        if text.strip():
            self.conversation.add({'kind': 'assistant', 'text': text, **meta})

    def _close_permission(self, request_id: str, item: dict, verdict: str, notify_view=True) -> None:
        item['verdict'] = verdict
        self.conversation.save()
        if notify_view:
            self.view.close_permission(request_id, verdict)

    # --- Claude Code events

    def _on_event(self, event: dict) -> None:
        if event.get('parent_tool_use_id'):
            return  # subagent messages: only the main thread is displayed
        handler = {
            'system': self._on_system,
            'stream_event': lambda e: self._on_stream(e['event']),
            'assistant': self._on_assistant,
            'user': self._on_tool_results,
            'control_request': self._on_control,
            'control_cancel_request': self._on_control_cancel,
            'result': self._on_result,
            'rate_limit_event': self._on_rate_limit,
            START_EVENT: self._on_started,
            EXIT_EVENT: self._on_exit,
        }.get(event.get('type'))
        if handler:
            handler(event)

    def _on_started(self, _event: dict) -> None:
        self._query_effort()
        self._query_context()

    def _query_effort(self) -> None:
        self.session.request(protocol.settings_request(),
                             lambda response: self.view.show_effort(applied_effort(response)))

    def _query_context(self) -> None:
        def answered(response):
            usage = parse_context(response)
            if usage:
                self.view.show_context(usage)
        self.session.request(protocol.context_usage_request(), answered)

    def _on_rate_limit(self, event: dict) -> None:
        limits = parse_limits(event)
        if limits:
            self._limits[self.provider.id] = limits
            self.view.show_limits(limits)

    def _on_system(self, event: dict) -> None:
        if event.get('subtype') == 'models':
            self._model_names[self.provider.id] = dict(event.get('models') or [])
            self.view.show_models(self.provider, event.get('models') or [])
            return
        conv = self.conversation
        session_id = event.get('session_id')
        if event.get('subtype') == 'init' and session_id and conv.session_id != session_id:
            conv.session_id = session_id
            conv.workdir = self.session.current_workdir
            conv.save(touch=False)

    def _on_stream(self, ev: dict) -> None:
        kind = ev.get('type')
        if kind == 'content_block_start':
            block = ev.get('content_block', {})
            if block.get('type') == 'thinking':
                self._finish_reply()
                self._finish_thinking()
                self._thinking = ''
                self._thinking_since = time.monotonic()
                self.view.begin_thinking()
                self._status('Pensando…')
            elif block.get('type') == 'text':
                self._finish_reply()
                self._finish_thinking()
                self._reply = ''
                self.view.begin_reply()
                self._status('Escribiendo…')
            elif block.get('type') == 'tool_use':
                self._finish_reply()
                self._finish_thinking()
                self._status(f"{tool_title(block.get('name', ''))}…")
        elif kind == 'content_block_delta':
            delta = ev.get('delta', {})
            if delta.get('type') == 'text_delta' and self._reply is not None:
                self._reply += delta.get('text', '')
                self.view.append_reply(delta.get('text', ''))
            elif delta.get('type') == 'thinking_delta' and self._thinking is not None:
                self._thinking += delta.get('thinking', '')
                self.view.append_thinking(delta.get('thinking', ''))
        elif kind == 'content_block_stop':
            self._finish_reply()
            self._finish_thinking()
            if self.busy:
                self._status('Pensando…')

    def _on_assistant(self, event: dict) -> None:
        for block in event['message'].get('content', []):
            if block.get('type') != 'tool_use' or block['id'] in self._tools:
                continue
            self._finish_reply()
            self._finish_thinking()
            tool_input = block.get('input') or {}
            self._tools[block['id']] = self.conversation.add(
                {'kind': 'tool', 'name': block['name'], 'input': clip(tool_input)})
            self._running_tools.add(block['id'])
            self.view.add_tool(block['id'], block['name'], tool_input)
            self._status(f"{tool_title(block['name'])}…")

    def _on_tool_results(self, event: dict) -> None:
        content = event.get('message', {}).get('content')
        for block in content if isinstance(content, list) else []:
            tool_id = block.get('tool_use_id')
            item = self._tools.get(tool_id)
            if block.get('type') != 'tool_result' or item is None:
                continue
            output = tool_result_text(block.get('content'))
            error = bool(block.get('is_error'))
            item.update(output=clip(output), error=error)
            images = [self.conversation.save_media(data, media_type)
                      for media_type, data in tool_result_images(block.get('content'))]
            if images:
                item['images'] = images
            self.conversation.save()
            self._running_tools.discard(tool_id)
            self.view.finish_tool(tool_id, output, error,
                                  [self.conversation.media_dir / name for name in images])
        if self.busy:
            self._status('Pensando…')

    def _on_control(self, event: dict) -> None:
        request = dict(event.get('request', {}), assistant=self.provider.name)
        request_id = event['request_id']
        if request.get('subtype') != 'can_use_tool':
            self.session.reject_control(request_id, 'No soportado por GNOME AI Lens')
            return
        self._finish_reply()
        self._finish_thinking()
        item = self.conversation.add({'kind': 'permission', 'verdict': None, 'request': clip({
            k: request.get(k)
            for k in ('tool_name', 'display_name', 'input', 'description', 'assistant')})})
        self._permissions[request_id] = (item, request)
        self.view.ask_permission(request_id, request)
        self._status('Esperando tu permiso')
        tool = request.get('display_name') or request.get('tool_name')
        self.view.notify(f'{self.provider.name} necesita permiso', f'Quiere usar {tool}.')

    def _on_control_cancel(self, event: dict) -> None:
        request_id = event.get('request_id')
        pending = self._permissions.pop(request_id, None)
        if pending:
            self._close_permission(request_id, pending[0], 'Cancelado')

    def _on_result(self, event: dict) -> None:
        self._finish_reply()
        self._finish_thinking()
        for request_id, (item, _request) in list(self._permissions.items()):
            self._close_permission(request_id, item, 'Sin respuesta')
        self._permissions.clear()
        self._running_tools.clear()
        failed = protocol.result_failed(event)
        detail = protocol.result_detail(event)
        if failed and self._resume_failed(detail):
            return
        self._query_context()
        if self._interrupted:
            self._push({'kind': 'note', 'text': 'Detenido.'})
        elif failed:
            self._push({'kind': 'error', 'text': detail})
        self._set_busy(False)
        self.view.conversation_changed(self.conversation)
        self._name(self.conversation)
        last = self.conversation.items[-1] if self.conversation.items else {}
        summary = last.get('text', '').strip()[:160] if last.get('kind') == 'assistant' else ''
        self.view.notify(f'{self.provider.name} respondió', summary or 'Listo.')

    def _name(self, conv: Conversation) -> None:
        """After the first reply, ask the agent for a short title (config 'smart_titles').
        Until it comes, and if it does not, the title is the first message."""
        users = [item for item in conv.items if item.get('kind') == 'user']
        replies = [item['text'] for item in conv.items if item.get('kind') == 'assistant']
        if not self.config.get('smart_titles') or len(users) != 1 or len(replies) != 1:
            return
        first_title = conv.title

        def named(title: str) -> None:
            if conv.title != first_title or not conv.path.exists():
                return  # renamed meanwhile, or deleted
            conv.title = title
            conv.save(touch=False)
            if conv is self.conversation:
                self.view.conversation_changed(conv)

        self._namer(conv.provider, users[0].get('text', ''), replies[0], named)

    def _on_exit(self, event: dict) -> None:
        self._finish_reply()
        self._finish_thinking()
        stderr = event.get('stderr', '').strip()
        if self._resume_failed(stderr):
            return
        if self.busy:
            reason = f':\n{stderr}' if stderr else f" (código {event.get('code')})."
            self._push({'kind': 'error', 'text': f'{self.provider.program} se cerró' + reason})
            self._set_busy(False)

    def _resume_failed(self, message: str) -> bool:
        """If the agent's session no longer exists (deleted, or from another directory),
        continue in a new one with the stored transcript. Returns True if that was the problem."""
        if not protocol.is_missing_session(message) or not self.session.session_id:
            return False
        self.session.reset(None, self.session.workdir)
        self.conversation.session_id = None
        if self.busy and self._last_content:
            self._push({'kind': 'note', 'text': f'No encontré la sesión original de '
                        f'{self.provider.program}; sigo con el texto guardado (sin las capturas '
                        'anteriores).'})
            users = [i for i, it in enumerate(self.conversation.items) if it.get('kind') == 'user']
            transcript = self.conversation.transcript(upto=users[-1], assistant=self.provider.name)
            self._send_content([transcript_block(transcript)] + self._last_content)
        else:
            self._needs_transcript = True
        return True
