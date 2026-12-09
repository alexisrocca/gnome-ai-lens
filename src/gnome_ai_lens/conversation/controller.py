"""The ongoing conversation: connects the Claude Code session, the history and the view.

The controller knows nothing about widgets. It builds outgoing messages, interprets
Claude Code events, stores everything in the conversation (history.Conversation)
and tells the view what to display through ConversationView. This keeps all the
logic testable without a display (tests/test_controller.py).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Protocol

from gi.repository import GLib

from ..claude import ClaudeSession, claude_bin, protocol
from ..claude.prompts import DEFAULT_QUESTION, capture_label, transcript_block
from ..claude.session import EXIT_EVENT, START_EVENT
from ..claude.tools import clip, tool_result_text
from ..claude.usage import ContextUsage, UsageLimit, applied_effort, parse_context, parse_limits
from ..desktop.images import image_png
from .history import Conversation, History, conversation_title

log = logging.getLogger(__name__)

Attachment = tuple[str, str]  # (capture path, app or window it comes from)


class ConversationView(Protocol):
    """What the controller needs from the user interface."""

    def show_conversation(self, conversation: Conversation) -> None:
        """Display a conversation from scratch (empty or reopened from the history)."""

    def add_item(self, item: dict) -> None:
        """Display an already stored item: user message, note or error."""

    def begin_reply(self) -> None: ...
    def append_reply(self, chunk: str) -> None: ...
    def end_reply(self) -> None: ...

    def add_tool(self, tool_id: str, name: str, tool_input: dict) -> None: ...
    def finish_tool(self, tool_id: str, output: str, error: bool) -> None: ...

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


class ConversationController:
    def __init__(self, config: dict, history: History, view: ConversationView,
                 session_factory: Callable[..., ClaudeSession] = ClaudeSession):
        self.config = config
        self.history = history
        self.view = view
        self.session = session_factory(config, self._on_event)
        self.conversation = history.new()
        self.busy = False
        self._interrupted = False
        self._reply: str | None = None           # reply currently arriving
        self._tools: dict[str, dict] = {}         # tool_use_id -> stored item
        self._running_tools: set[str] = set()
        self._permissions: dict[str, tuple[dict, dict]] = {}  # request_id -> (item, request)
        self._last_content: protocol.Content | None = None   # for retries
        self._needs_transcript = False            # context goes as text (no session)
        self.limits: list[UsageLimit] = []        # account-wide: kept across conversations

    # --- actions

    def send(self, text: str, attachments: Sequence[Attachment] = ()) -> bool:
        """Send a message with its captures. False if it could not be sent (busy or error)."""
        if self.busy or not (text or attachments):
            return False
        conv = self.conversation
        content: protocol.Content = []
        images = []
        try:
            for path, source in attachments:
                png = image_png(path, self.config['max_image_side'])
                images.append({'file': conv.save_image(png), 'source': source})
                content += [protocol.text_block(capture_label(source)), protocol.image_block(png)]
        except (GLib.Error, OSError) as error:
            self._push({'kind': 'error', 'text': f'No se pudo leer la captura: {error}'})
            return False
        content.append(protocol.text_block(text or DEFAULT_QUESTION))
        if self._needs_transcript and conv.items:
            content.insert(0, transcript_block(conv.transcript()))
        self._needs_transcript = False

        if not conv.items:
            conv.title = conversation_title(text, attachments)
        self._push({'kind': 'user', 'text': text, 'images': images})
        self.view.conversation_changed(conv)
        self._last_content = content
        self._set_busy(True, 'Pensando…')
        self._send_content(content)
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
        """Change the effort level (None: the model's default). It applies right away
        if Claude Code is running, and to every process started afterwards."""
        self.config['effort'] = effort
        if not self.session.request(protocol.effort_request(effort),
                                    lambda _response: self._query_effort()):
            self.view.show_effort(effort)

    def new_conversation(self) -> None:
        self._abandon()
        self.conversation = self.history.new()
        self.session.reset()
        self._needs_transcript = False
        self.view.show_conversation(self.conversation)

    def open_conversation(self, conversation: Conversation) -> None:
        if conversation is self.conversation:
            return
        self._abandon()
        self.conversation = conversation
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
        """Start Claude Code ahead of time so the first reply does not have to wait."""
        try:
            self.session.ensure_started()
        except OSError as error:
            log.warning('could not start Claude Code: %s', error)

    def shutdown(self) -> None:
        self.session.stop()

    # --- state

    def _abandon(self) -> None:
        """Leave the current conversation: store what was arriving and stop the process."""
        self._finish_reply()
        self.session.stop()
        self._tools.clear()
        self._running_tools.clear()
        self._permissions.clear()
        self._last_content = None
        self._set_busy(False)
        self.view.show_context(None)

    def _set_busy(self, busy: bool, status: str | None = None) -> None:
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
            self._push({'kind': 'error',
                        'text': f'No se pudo iniciar Claude Code ({claude_bin()}): {error}'})
            self._set_busy(False)

    def _finish_reply(self) -> None:
        if self._reply is None:
            return
        text, self._reply = self._reply, None
        self.view.end_reply()
        if text.strip():
            self.conversation.add({'kind': 'assistant', 'text': text})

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
            self.limits = limits
            self.view.show_limits(limits)

    def _on_system(self, event: dict) -> None:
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
            if block.get('type') == 'text':
                self._finish_reply()
                self._reply = ''
                self.view.begin_reply()
                self._status('Escribiendo…')
            elif block.get('type') == 'tool_use':
                self._finish_reply()
                self._status(f"Preparando {block.get('name', '')}…")
        elif kind == 'content_block_delta':
            delta = ev.get('delta', {})
            if delta.get('type') == 'text_delta' and self._reply is not None:
                self._reply += delta.get('text', '')
                self.view.append_reply(delta.get('text', ''))
        elif kind == 'content_block_stop':
            self._finish_reply()
            if self.busy:
                self._status('Pensando…')

    def _on_assistant(self, event: dict) -> None:
        for block in event['message'].get('content', []):
            if block.get('type') != 'tool_use' or block['id'] in self._tools:
                continue
            self._finish_reply()
            tool_input = block.get('input') or {}
            self._tools[block['id']] = self.conversation.add(
                {'kind': 'tool', 'name': block['name'], 'input': clip(tool_input)})
            self._running_tools.add(block['id'])
            self.view.add_tool(block['id'], block['name'], tool_input)
            self._status(f"Usando {block['name']}…")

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
            self.conversation.save()
            self._running_tools.discard(tool_id)
            self.view.finish_tool(tool_id, output, error)
        if self.busy:
            self._status('Pensando…')

    def _on_control(self, event: dict) -> None:
        request = event.get('request', {})
        request_id = event['request_id']
        if request.get('subtype') != 'can_use_tool':
            self.session.reject_control(request_id, 'No soportado por GNOME AI Lens')
            return
        self._finish_reply()
        item = self.conversation.add({'kind': 'permission', 'verdict': None, 'request': clip({
            k: request.get(k) for k in ('tool_name', 'display_name', 'input', 'description')})})
        self._permissions[request_id] = (item, request)
        self.view.ask_permission(request_id, request)
        self._status('Esperando tu permiso')
        tool = request.get('display_name') or request.get('tool_name')
        self.view.notify('Claude necesita permiso', f'Quiere usar {tool}.')

    def _on_control_cancel(self, event: dict) -> None:
        request_id = event.get('request_id')
        pending = self._permissions.pop(request_id, None)
        if pending:
            self._close_permission(request_id, pending[0], 'Cancelado')

    def _on_result(self, event: dict) -> None:
        self._finish_reply()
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
        last = self.conversation.items[-1] if self.conversation.items else {}
        summary = last.get('text', '').strip()[:160] if last.get('kind') == 'assistant' else ''
        self.view.notify('Claude respondió', summary or 'Listo.')

    def _on_exit(self, event: dict) -> None:
        self._finish_reply()
        stderr = event.get('stderr', '').strip()
        if self._resume_failed(stderr):
            return
        if self.busy:
            reason = f':\n{stderr}' if stderr else f" (código {event.get('code')})."
            self._push({'kind': 'error', 'text': 'Claude Code se cerró' + reason})
            self._set_busy(False)

    def _resume_failed(self, message: str) -> bool:
        """If the Claude Code session no longer exists (deleted, or from another directory),
        continue in a new one with the stored transcript. Returns True if that was the problem."""
        if not protocol.is_missing_session(message) or not self.session.session_id:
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
