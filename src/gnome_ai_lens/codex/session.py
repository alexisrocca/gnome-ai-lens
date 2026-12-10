"""The Codex app server (`codex app-server`) behind ClaudeSession's interface.

ClaudeSession runs the process (threads, idle timeout, generations); this class
speaks Codex's JSON-RPC and emits the Claude Code events the controller expects.
The thread (Codex's conversation) is opened with the first message, so starting
the process ahead of time leaves nothing behind in Codex's history.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable

from gi.repository import GLib

from .. import __version__
from ..claude import protocol as claude
from ..claude.prompts import system_prompt
from ..claude.session import EXIT_EVENT, ClaudeSession, EventHandler, ResponseHandler
from . import protocol
from .command import build_argv

log = logging.getLogger(__name__)

ResultHandler = Callable[[dict | None, str | None], None]  # (result, error message)


class CodexSession(ClaudeSession):
    program = 'Codex'

    def __init__(self, config: dict, on_event: EventHandler):
        super().__init__(config, on_event)
        self._clear()

    def _clear(self) -> None:
        self._next_id = 0
        self._calls: dict[int, ResultHandler] = {}       # our requests awaiting a result
        self._approvals: dict[str, tuple[int, str]] = {}  # request_id -> (JSON-RPC id, method)
        self._thread_state = 'none'                       # none, opening, open
        self._queued: list[claude.Content] = []           # messages waiting for the thread
        self._turn_id: str | None = None
        self._stop_turn = False                           # interrupt once the turn has an id
        self._effort: str | None = None                   # the thread's default effort
        self._effort_waiters: list[ResponseHandler] = []
        self._context: dict | None = None
        self._items: dict[str, dict] = {}                 # tool use items in progress
        self._replies: dict[str, bool] = {}               # agent message id -> got deltas
        self._reasoning: dict[str, bool] = {}             # reasoning item id -> got deltas
        self._last_error: str | None = None

    # --- ClaudeSession interface

    def argv(self) -> tuple[list[str], str]:
        _argv, workdir = super().argv()
        return build_argv(), workdir

    def _handshake(self) -> None:
        self._call('initialize', protocol.initialize(__version__))
        self._write(protocol.notification('initialized'))
        self._call('account/rateLimits/read', None, self._on_rate_limits_read)
        self._call('model/list', {}, self._on_models)

    def stop(self) -> None:
        super().stop()
        self._clear()

    def send(self, content: claude.Content) -> None:
        self.ensure_started()
        self.in_turn = True
        self._disarm_idle()
        if self._thread_state == 'open':
            self._start_turn(content)
            return
        self._queued.append(content)
        if self._thread_state == 'none':
            self._open_thread()

    def answer_permission(self, request_id: str, allow: bool, tool_input: dict,
                          rules: list[dict] | None = None) -> None:
        pending = self._approvals.pop(request_id, None)
        if pending:
            self._write(protocol.result(pending[0], protocol.decision(allow, rules)))

    def reject_control(self, request_id: str, message: str) -> None:
        pending = self._approvals.pop(request_id, None)
        if pending:
            self._write(protocol.error(pending[0], message))

    def request(self, request: dict, on_response: ResponseHandler) -> bool:
        """Claude Code's control requests, answered from what Codex has reported."""
        if not self.running():
            return False
        subtype = request.get('subtype')
        if subtype == 'get_settings' and not (self.config.get('codex_effort') or self._effort):
            self._effort_waiters.append(on_response)  # known once the thread opens
            return True
        if subtype == 'get_context_usage':
            answer = self._context
        elif subtype == 'get_settings':
            answer = self._settings()
        elif subtype == 'apply_flag_settings':
            answer = {}  # the effort is sent with each turn, from the configuration
        else:
            answer = None
        GLib.idle_add(self._answer, self._generation, on_response, answer)
        return True

    def _answer(self, generation: int, on_response: ResponseHandler, answer) -> bool:
        if generation == self._generation:  # never after the process stopped
            on_response(answer)
        return GLib.SOURCE_REMOVE

    def interrupt(self) -> None:
        if not self.in_turn:
            return
        if self._turn_id:
            self._call('turn/interrupt', {'threadId': self.session_id, 'turnId': self._turn_id})
        elif self._queued:
            # The thread is still opening: the message never reached Codex.
            self._queued.clear()
            self._emit(protocol.turn_result({'status': 'interrupted'}, None))
        else:
            self._stop_turn = True  # turn/start was sent: stop it as soon as it has an id

    # --- requests to Codex

    def _call(self, method: str, params: dict | None,
              on_result: ResultHandler | None = None) -> None:
        self._next_id += 1
        if on_result:
            self._calls[self._next_id] = on_result
        self._write(protocol.request(self._next_id, method, params))

    def _settings(self) -> dict:
        return {'applied': {'effort': self.config.get('codex_effort') or self._effort}}

    def _open_thread(self) -> None:
        self._thread_state = 'opening'
        params = protocol.thread_params(self.config, self.current_workdir,
                                        system_prompt(self.current_workdir))
        if self.session_id:
            self._call('thread/resume', dict(params, threadId=self.session_id), self._on_thread)
        else:
            self._call('thread/start', params, self._on_thread)

    def _on_thread(self, result: dict | None, error: str | None) -> None:
        if error is not None:
            self._thread_state = 'none'
            self._queued.clear()
            if protocol.is_missing_thread(error):
                error = f'{claude.MISSING_SESSION}: {error}'
            self._emit(protocol.failure(error))
            return
        thread = result.get('thread') or {}
        self._thread_state = 'open'
        self._effort = result.get('reasoningEffort')
        self._emit({'type': 'system', 'subtype': 'init', 'session_id': thread.get('id'),
                    'model': result.get('model')})
        waiters, self._effort_waiters = self._effort_waiters, []
        for waiter in waiters:
            waiter(self._settings())
        queued, self._queued = self._queued, []
        for content in queued:
            self._start_turn(content)

    def _start_turn(self, content: claude.Content) -> None:
        params = {'threadId': self.session_id, 'input': protocol.user_input(content)}
        if self.config.get('codex_effort'):
            params['effort'] = self.config['codex_effort']
        self._last_error = None
        self._call('turn/start', params, self._on_turn_started)

    def _on_turn_started(self, result: dict | None, error: str | None) -> None:
        if error is not None:
            self._emit(protocol.failure(error))
        else:
            self._turn_began(((result or {}).get('turn') or {}).get('id'))

    def _turn_began(self, turn_id: str | None) -> None:
        if not turn_id or turn_id == self._turn_id:
            return
        self._turn_id = turn_id
        if self._stop_turn:
            self._stop_turn = False
            self.interrupt()

    def _on_models(self, result: dict | None, _error: str | None) -> None:
        event = protocol.models_event(result)
        if event:
            self._emit(event)

    def _on_rate_limits_read(self, result: dict | None, _error: str | None) -> None:
        if result and result.get('rateLimits'):
            self._emit(protocol.rate_limit_event(result['rateLimits']))

    # --- messages from Codex

    def _handle(self, message: dict) -> None:
        if message.get('type') == EXIT_EVENT:
            self._emit(message)
        elif 'method' in message and 'id' in message:
            self._on_server_request(message)
        elif 'method' in message:
            self._on_notification(message['method'], message.get('params') or {})
        elif 'id' in message:
            on_result = self._calls.pop(message['id'], None)
            failure = message.get('error')
            if failure is not None:
                log.debug('Codex request %s failed: %s', message['id'], failure)
            if on_result:
                on_result(message.get('result'),
                          None if failure is None else str(failure.get('message') or failure))

    def _on_server_request(self, message: dict) -> None:
        method, params = message['method'], message.get('params') or {}
        if method not in protocol.APPROVALS:
            log.debug('unsupported Codex request: %s', method)
            self._write(protocol.error(message['id'], protocol.UNSUPPORTED))
            return
        request_id = f"codex-{message['id']}"
        self._approvals[request_id] = (message['id'], method)
        item = self._items.get(params.get('itemId'))
        self._emit({'type': 'control_request', 'request_id': request_id,
                    'request': protocol.permission_request(method, params, item)})

    def _on_notification(self, method: str, params: dict) -> None:
        item = params.get('item') or {}
        if method == 'turn/started':
            self._turn_began((params.get('turn') or {}).get('id'))
        elif method == 'item/started':
            self._on_item(item, started=True)
        elif method == 'item/agentMessage/delta':
            if params.get('itemId') in self._replies:
                self._replies[params['itemId']] = True
                self._text_event('content_block_delta', params.get('delta') or '')
        elif method == 'item/reasoning/summaryTextDelta':
            if params.get('itemId') in self._reasoning:
                self._reasoning[params['itemId']] = True
                self._text_event('content_block_delta', params.get('delta') or '', 'thinking')
        elif method == 'item/reasoning/summaryPartAdded':
            if self._reasoning.get(params.get('itemId')):
                self._text_event('content_block_delta', '\n\n', 'thinking')
        elif method == 'turn/plan/updated':
            for event in protocol.plan_events(params, f'codex-plan-{uuid.uuid4().hex[:12]}'):
                self._emit(event)
        elif method == 'item/completed':
            self._on_item(item, started=False)
        elif method == 'turn/completed':
            self._turn_id = None
            self._stop_turn = False
            self._items.clear()
            self._replies.clear()
            self._reasoning.clear()
            self._emit(protocol.turn_result(params.get('turn') or {}, self._last_error))
        elif method == 'error' and not params.get('willRetry'):
            self._last_error = (params.get('error') or {}).get('message')
        elif method == 'serverRequest/resolved':
            request_id = f"codex-{params.get('requestId')}"
            if self._approvals.pop(request_id, None):
                self._emit({'type': 'control_cancel_request', 'request_id': request_id})
        elif method == 'thread/tokenUsage/updated':
            self._context = protocol.context_usage(params.get('tokenUsage')) or self._context
        elif method == 'account/rateLimits/updated':
            self._emit(protocol.rate_limit_event(params.get('rateLimits') or {}))

    def _on_item(self, item: dict, started: bool) -> None:
        item_id = item.get('id')
        if item.get('type') == 'agentMessage':
            if started:
                self._replies[item_id] = False
                self._text_event('content_block_start')
            elif item_id in self._replies:
                if not self._replies.pop(item_id) and item.get('text'):
                    self._text_event('content_block_delta', item['text'])  # never streamed
                self._text_event('content_block_stop')
            return
        if item.get('type') == 'reasoning':
            if started:
                self._reasoning[item_id] = False
                self._text_event('content_block_start', block='thinking')
            elif item_id in self._reasoning:
                summary = '\n\n'.join(part if isinstance(part, str) else part.get('text', '')
                                       for part in item.get('summary') or [])
                if not self._reasoning.pop(item_id) and summary:
                    self._text_event('content_block_delta', summary, 'thinking')  # never streamed
                self._text_event('content_block_stop')
            return
        if item.get('type') == 'webSearch' and started:
            return  # the query is only known once it ends: show it then
        if started:
            self._items[item_id] = item
        elif item.get('type') == 'webSearch':
            for event in protocol.tool_events(item, started=True):
                self._emit(event)
        else:
            self._items.pop(item_id, None)
        for event in protocol.tool_events(item, started):
            self._emit(event)

    def _text_event(self, kind: str, text: str = '', block: str = 'text') -> None:
        """A Claude Code stream event for a text or thinking block."""
        event = {'type': kind}
        if kind == 'content_block_start':
            event['content_block'] = {'type': block}
        elif kind == 'content_block_delta' and block == 'thinking':
            event['delta'] = {'type': 'thinking_delta', 'thinking': text}
        elif kind == 'content_block_delta':
            event['delta'] = {'type': 'text_delta', 'text': text}
        self._emit({'type': 'stream_event', 'event': event})
