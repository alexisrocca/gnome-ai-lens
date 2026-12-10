"""The Claude Code process (`claude -p` in stream-json mode) and its lifecycle.

One process per conversation. Output is read on dedicated threads and every event
is delivered on the GTK thread (GLib.idle_add). The message format lives in
protocol.py and the arguments in command.py.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import signal
import subprocess
import threading
from collections.abc import Callable

from gi.repository import GLib

from . import protocol
from .command import build_argv

log = logging.getLogger(__name__)

EventHandler = Callable[[dict], None]
ResponseHandler = Callable[[dict | None], None]
START_EVENT = '_started'  # own event: a new process started (sent before any message)
EXIT_EVENT = '_exit'      # own event: the process ended by itself
_STDERR_LINES = 20


class ClaudeSession:
    """Conversation with Claude Code. Events reach on_event on the GTK thread.

    The rest of the app speaks this class's interface and Claude Code's event
    vocabulary; other agents (codex.CodexSession) subclass it and translate.

    Besides Claude Code's own events, on_event receives {'type': '_started'} right
    after a new process starts, and {'type': '_exit', 'code', 'stderr'} when the
    process ends by itself (not when we stop it). Answers to our own control requests
    go to the callback given to request(), not to on_event.

    After config['idle_minutes'] without use (0 or None: never) the process is closed
    to free memory; the next message reopens it with --resume, keeping the context.
    It is never closed during a turn (including an unanswered permission request).
    """

    program = 'Claude Code'  # shown in errors

    def __init__(self, config: dict, on_event: EventHandler):
        self.config = config
        self.on_event = on_event
        self.proc: subprocess.Popen | None = None
        self.session_id: str | None = None       # session to resume, or the current one
        self.workdir: str | None = None          # working directory of the resumed conversation
        self.current_workdir: str | None = None  # the one used by the current process
        self.in_turn = False                     # a message was sent and its result has not arrived
        self._generation = 0                     # discards events from previous processes
        self._idle_timer = 0
        self._pending: dict[str, ResponseHandler] = {}  # request_id -> callback

    # --- lifecycle

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def argv(self) -> tuple[list[str], str]:
        workdir = self.workdir or os.path.expanduser(self.config['workdir'])
        return build_argv(self.config, workdir, self.session_id), workdir

    def ensure_started(self) -> None:
        """Start the process unless it is running. May raise OSError."""
        if self.running():
            return
        argv, workdir = self.argv()
        log.debug('starting %s in %s (session %s)', self.program, workdir, self.session_id)
        self.current_workdir = workdir
        self._generation += 1
        self.proc = subprocess.Popen(
            argv, cwd=workdir if os.path.isdir(workdir) else None,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding='utf-8', bufsize=1, start_new_session=True)
        stderr_tail: list[str] = []
        stderr_reader = threading.Thread(target=self._read_stderr,
                                         args=(self.proc, stderr_tail), daemon=True)
        stderr_reader.start()
        threading.Thread(target=self._read_stdout,
                         args=(self.proc, self._generation, stderr_reader, stderr_tail),
                         daemon=True).start()
        self._handshake()
        self._arm_idle()
        self.on_event({'type': START_EVENT})

    def _handshake(self) -> None:
        """First messages to a new process."""
        self._write(protocol.control_request({'subtype': 'initialize', 'hooks': None}))

    def reset(self, session_id: str | None = None, workdir: str | None = None) -> None:
        """Stop the process; the next message resumes session_id (or starts a new session)."""
        self.stop()
        self.session_id = session_id
        self.workdir = workdir

    def suspend(self) -> None:
        """Close the process but keep the session: the next message resumes it with --resume."""
        # Claude Code sessions are per directory: resume it in the same one.
        self.reset(self.session_id, self.current_workdir or self.workdir)

    def stop(self) -> None:
        """Stop the process and forget the session. Does not emit the _exit event."""
        self._disarm_idle()
        self.in_turn = False
        self._generation += 1
        self.session_id = None
        self._pending.clear()
        if self.running():
            with contextlib.suppress(OSError):
                os.killpg(self.proc.pid, signal.SIGTERM)
        if self.proc and self.proc.stdin:
            self.proc.stdin.close()  # stdout and stderr are closed by their threads
        self.proc = None

    # --- messages

    def send(self, content: protocol.Content) -> None:
        """Send a user message. Raises OSError if Claude Code cannot start."""
        self.ensure_started()
        self.in_turn = True
        self._disarm_idle()
        self._write(protocol.user_message(content, self.session_id))

    def answer_permission(self, request_id: str, allow: bool, tool_input: dict,
                          rules: list[dict] | None = None) -> None:
        self._write(protocol.permission_response(request_id, allow, tool_input, rules))

    def reject_control(self, request_id: str, message: str) -> None:
        self._write(protocol.error_response(request_id, message))

    def request(self, request: dict, on_response: ResponseHandler) -> bool:
        """Send a control request to the running process. on_response gets the answer
        (None if it failed); it is never called if the process stops first.
        Returns False, without sending anything, if no process is running."""
        if not self.running():
            return False
        message = protocol.control_request(request)
        self._pending[message['request_id']] = on_response
        self._write(message)
        return True

    def interrupt(self) -> None:
        if self.running():
            self._write(protocol.control_request({'subtype': 'interrupt'}))

    # --- idle timeout

    def _arm_idle(self) -> None:
        self._disarm_idle()
        minutes = self.config.get('idle_minutes')
        if minutes and minutes > 0 and self.running() and not self.in_turn:
            self._idle_timer = GLib.timeout_add(max(1, round(minutes * 60_000)), self._on_idle)

    def _disarm_idle(self) -> None:
        if self._idle_timer:
            GLib.source_remove(self._idle_timer)
            self._idle_timer = 0

    def _on_idle(self) -> bool:
        self._idle_timer = 0
        if self.running() and not self.in_turn:
            log.debug('%s idle: closing it (session %s)', self.program, self.session_id)
            self.suspend()
        return GLib.SOURCE_REMOVE

    # --- process input and output

    def _write(self, message: dict) -> None:
        try:
            self.proc.stdin.write(json.dumps(message) + '\n')
            self.proc.stdin.flush()
        except (OSError, ValueError, AttributeError) as error:
            self.on_event({'type': EXIT_EVENT, 'code': -1, 'stderr': str(error)})

    @staticmethod
    def _read_stderr(proc: subprocess.Popen, tail: list[str]) -> None:
        with proc.stderr:
            for line in proc.stderr:
                tail.append(line.rstrip())
                del tail[:-_STDERR_LINES]

    def _read_stdout(self, proc: subprocess.Popen, generation: int,
                     stderr_reader: threading.Thread, stderr_tail: list[str]) -> None:
        with proc.stdout:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    log.debug('non-JSON line: %s', line.rstrip())
                    continue
                GLib.idle_add(self._dispatch, generation, event)
        code = proc.wait()
        if not proc.stdin.closed:
            with contextlib.suppress(OSError):
                proc.stdin.close()
        log.debug('%s exited with code %s', self.program, code)
        stderr_reader.join(2)  # the exit reason is usually on stderr
        GLib.idle_add(self._dispatch, generation,
                      {'type': EXIT_EVENT, 'code': code, 'stderr': '\n'.join(stderr_tail)})

    def _dispatch(self, generation: int, message: dict) -> bool:
        if generation == self._generation:  # else from a process we already stopped
            self._handle(message)
        return GLib.SOURCE_REMOVE

    def _handle(self, message: dict) -> None:
        """A line from the process (or our own _exit event)."""
        if message.get('type') == 'control_response':
            self._on_response(message.get('response') or {})
        else:
            self._emit(message)

    def _emit(self, event: dict) -> None:
        """Track the session state an event reveals and pass the event on."""
        kind = event.get('type')
        if kind == 'system' and event.get('subtype') == 'init':
            self.session_id = event.get('session_id') or self.session_id
        elif kind == 'result':
            self.in_turn = False
            self._arm_idle()
        elif kind == EXIT_EVENT:
            self.in_turn = False
            self._disarm_idle()
        self.on_event(event)

    def _on_response(self, response: dict) -> None:
        on_response = self._pending.pop(response.get('request_id'), None)
        if on_response is None:
            return  # initialize, interrupt or permission answers: nothing to do
        if response.get('subtype') == 'success':
            on_response(response.get('response') or {})
        else:
            log.debug('control request failed: %s', response.get('error'))
            on_response(None)
