"""Conversación con Claude Code: un proceso `claude -p` en modo stream-json.

Protocolo (una línea JSON por mensaje, en ambos sentidos):
  → {"type": "user", "message": {...}}                 mensaje del usuario
  ← system/init, stream_event, assistant, user, result  eventos de la respuesta
  ← control_request can_use_tool                        pedido de permiso
  → control_response {behavior: allow|deny}             respuesta del usuario

Los pedidos de permiso llegan por stdio gracias a --permission-prompt-tool stdio;
--permission-mode default fuerza a que lo que modifica algo pregunte, sea cual
sea la configuración de Claude Code del usuario.
"""

import json
import logging
import os
import signal
import subprocess
import threading
import uuid

from gi.repository import GLib

from .config import claude_bin
from .prompts import system_prompt

log = logging.getLogger(__name__)
MISSING_SESSION = 'No conversation found'


def is_missing_session(message):
    """¿Falló porque la sesión de --resume ya no existe?"""
    return MISSING_SESSION in (message or '')


class ClaudeSession:
    """Un proceso `claude -p` por conversación. Los eventos llegan a on_event en el hilo de GTK.

    Además de los eventos de Claude Code, on_event recibe {'type': '_exit', 'code',
    'stderr'} cuando el proceso termina solo (no cuando lo cortamos nosotros).

    Sin uso durante config['idle_minutes'] (0 o None: nunca), el proceso se cierra para
    no ocupar memoria; el próximo mensaje lo vuelve a abrir con --resume, con el mismo
    contexto. Nunca se cierra con un turno en curso (incluido un permiso sin responder).
    """

    def __init__(self, config, on_event):
        self.config = config
        self.on_event = on_event
        self.proc = None
        self.session_id = None       # sesión a retomar o la actual
        self.workdir = None          # carpeta de la conversación retomada
        self.current_workdir = None  # la que usa el proceso actual
        self.generation = 0          # descarta eventos de procesos anteriores
        self.in_turn = False         # mandamos un mensaje y todavía no llegó el result
        self._idle_timer = 0

    # --- proceso

    def argv(self):
        workdir = self.workdir or os.path.expanduser(self.config['workdir'])
        argv = [claude_bin(), '-p',
                '--input-format', 'stream-json',
                '--output-format', 'stream-json',
                '--verbose', '--include-partial-messages',
                '--permission-mode', 'default',
                '--permission-prompt-tool', 'stdio',
                '--append-system-prompt', system_prompt(workdir)]
        if self.config.get('auto_allow'):
            argv += ['--allowedTools', ','.join(self.config['auto_allow'])]
        if self.config.get('model'):
            argv += ['--model', self.config['model']]
        if not self.config.get('mcp'):
            argv += ['--strict-mcp-config']
        if self.session_id:
            argv += ['--resume', self.session_id]
        return argv, workdir

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def ensure_started(self):
        """Arrancar el proceso si no está corriendo. Puede lanzar OSError."""
        if self.running():
            return
        argv, workdir = self.argv()
        log.debug('iniciando %s', ' '.join(argv[:2] + argv[-2:]))
        self.current_workdir = workdir
        self.generation += 1
        self.proc = subprocess.Popen(
            argv, cwd=workdir if os.path.isdir(workdir) else None,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding='utf-8', bufsize=1, start_new_session=True)
        stderr_tail = []
        stderr_reader = threading.Thread(target=self._read_stderr,
                                         args=(self.proc, stderr_tail), daemon=True)
        stderr_reader.start()
        threading.Thread(target=self._read_stdout,
                         args=(self.proc, self.generation, stderr_reader, stderr_tail),
                         daemon=True).start()
        self._control({'subtype': 'initialize', 'hooks': None})
        self._arm_idle()

    def reset(self, session_id=None, workdir=None):
        """Cortar el proceso; el próximo mensaje retoma session_id (o empieza otra sesión)."""
        self.stop()
        self.session_id = session_id
        self.workdir = workdir

    def suspend(self):
        """Cerrar el proceso sin perder la sesión: el próximo mensaje la retoma con --resume."""
        session_id = self.session_id
        workdir = self.current_workdir or self.workdir
        self.stop()
        self.session_id = session_id
        self.workdir = workdir  # las sesiones de Claude Code son por carpeta

    def stop(self):
        self._disarm_idle()
        self.in_turn = False
        self.generation += 1
        self.session_id = None
        if self.running():
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                pass
        if self.proc and self.proc.stdin:
            self.proc.stdin.close()  # stdout y stderr los cierran sus hilos
        self.proc = None

    # --- mensajes

    def send(self, content):
        """Mandar un mensaje del usuario (lista de bloques de contenido)."""
        self.ensure_started()
        self.in_turn = True
        self._disarm_idle()
        self._write({'type': 'user', 'message': {'role': 'user', 'content': content},
                     'parent_tool_use_id': None, 'session_id': self.session_id or ''})

    def answer_permission(self, request_id, allow, tool_input, rules=None):
        if allow:
            response = {'behavior': 'allow', 'updatedInput': tool_input}
            if rules:
                response['updatedPermissions'] = rules
        else:
            response = {'behavior': 'deny', 'message': 'El usuario denegó este permiso.'}
        self._write({'type': 'control_response',
                     'response': {'subtype': 'success', 'request_id': request_id,
                                  'response': response}})

    def reject_control(self, request_id, message):
        self._write({'type': 'control_response',
                     'response': {'subtype': 'error', 'request_id': request_id,
                                  'error': message}})

    def interrupt(self):
        if self.running():
            self._control({'subtype': 'interrupt'})

    # --- internos

    def _arm_idle(self):
        self._disarm_idle()
        minutes = self.config.get('idle_minutes')
        if minutes and minutes > 0 and self.running() and not self.in_turn:
            self._idle_timer = GLib.timeout_add(max(1, round(minutes * 60000)), self._on_idle)

    def _disarm_idle(self):
        if self._idle_timer:
            GLib.source_remove(self._idle_timer)
            self._idle_timer = 0

    def _on_idle(self):
        self._idle_timer = 0
        if self.running() and not self.in_turn:
            log.debug('Claude Code sin uso: se cierra (sesión %s)', self.session_id)
            self.suspend()
        return GLib.SOURCE_REMOVE

    def _control(self, request):
        self._write({'type': 'control_request', 'request_id': str(uuid.uuid4()),
                     'request': request})

    def _write(self, message):
        try:
            self.proc.stdin.write(json.dumps(message) + '\n')
            self.proc.stdin.flush()
        except (OSError, ValueError, AttributeError) as error:
            self.on_event({'type': '_exit', 'code': -1, 'stderr': str(error)})

    @staticmethod
    def _read_stderr(proc, tail):
        with proc.stderr:
            for line in proc.stderr:
                tail.append(line.rstrip())
                del tail[:-20]

    def _read_stdout(self, proc, generation, stderr_reader, stderr_tail):
        with proc.stdout:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    log.debug('línea que no es JSON: %s', line.rstrip())
                    continue
                GLib.idle_add(self._dispatch, generation, event)
        code = proc.wait()
        if not proc.stdin.closed:
            try:
                proc.stdin.close()
            except OSError:
                pass
        log.debug('Claude Code terminó con código %s', code)
        stderr_reader.join(2)  # el motivo de la salida suele estar en stderr
        GLib.idle_add(self._dispatch, generation,
                      {'type': '_exit', 'code': code, 'stderr': '\n'.join(stderr_tail)})

    def _dispatch(self, generation, event):
        if generation != self.generation:
            return GLib.SOURCE_REMOVE
        if event.get('type') == 'system' and event.get('subtype') == 'init':
            self.session_id = event.get('session_id') or self.session_id
        if event.get('type') in ('result', '_exit'):
            self.in_turn = False
            if event['type'] == 'result':
                self._arm_idle()
            else:
                self._disarm_idle()
        if event.get('type') != 'control_response':
            self.on_event(event)
        return GLib.SOURCE_REMOVE
