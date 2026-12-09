#!/usr/bin/env python3
"""Imitación de `claude -p --input-format stream-json --output-format stream-json`.

Reproduce lo que hace Claude Code real en las partes que usa Claude Lens, sin
red ni costo:

- Responde "eco (N imágenes): <texto>" a cada mensaje, o el texto tal cual si
  empieza con DECÍ: (para probar cómo se muestran respuestas).
- Si el texto dice PERMISO, pide permiso para un Bash y responde según la decisión.
- Con --resume <MISSING_SESSION> falla como la real: "No conversation found".
- FAKE_CLAUDE_LOG=<archivo> registra los argumentos de cada ejecución (una línea JSON)
  y guarda los mensajes de cada sesión en <archivo>.sesiones.json, para que --resume
  recuerde lo anterior como la real: HISTORIA responde los mensajes previos de la sesión.
"""

import json
import os
import sys
import uuid

MISSING_SESSION = '00000000-0000-0000-0000-000000000000'
args = sys.argv[1:]
if os.environ.get('FAKE_CLAUDE_LOG'):
    with open(os.environ['FAKE_CLAUDE_LOG'], 'a') as log:
        log.write(json.dumps(args) + '\n')
resume = args[args.index('--resume') + 1] if '--resume' in args else None
session = resume or str(uuid.uuid4())


STATE = os.environ.get('FAKE_CLAUDE_LOG', '') and os.environ['FAKE_CLAUDE_LOG'] + '.sesiones.json'


def history(add=None):
    """Los mensajes anteriores de esta sesión; con add, además lo agrega."""
    if not STATE:
        return []
    try:
        with open(STATE) as file:
            sessions = json.load(file)
    except (OSError, ValueError):
        sessions = {}
    previous = list(sessions.get(session, []))
    if add is not None:
        sessions[session] = previous + [add]
        with open(STATE, 'w') as file:
            json.dump(sessions, file)
    return previous


def out(message):
    print(json.dumps(message), flush=True)


if resume == MISSING_SESSION:
    print(f'No conversation found with session ID: {resume}', file=sys.stderr, flush=True)
    out({'type': 'result', 'subtype': 'error_during_execution', 'is_error': True,
         'session_id': resume, 'errors': [f'No conversation found with session ID: {resume}']})
    sys.exit(1)


def text_reply(reply):
    out({'type': 'stream_event', 'session_id': session, 'parent_tool_use_id': None,
         'event': {'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}}})
    half = len(reply) // 2
    for chunk in (reply[:half], reply[half:]):
        out({'type': 'stream_event', 'session_id': session, 'parent_tool_use_id': None,
             'event': {'type': 'content_block_delta', 'index': 0,
                       'delta': {'type': 'text_delta', 'text': chunk}}})
    out({'type': 'stream_event', 'session_id': session, 'parent_tool_use_id': None,
         'event': {'type': 'content_block_stop', 'index': 0}})
    out({'type': 'assistant', 'session_id': session, 'parent_tool_use_id': None,
         'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': reply}]}})


def ask_permission():
    """Pide permiso para un Bash; devuelve True si el usuario lo permitió."""
    request_id = str(uuid.uuid4())
    out({'type': 'control_request', 'request_id': request_id, 'request': {
        'subtype': 'can_use_tool', 'tool_name': 'Bash', 'display_name': 'Bash',
        'input': {'command': 'touch /tmp/claude-lens-test', 'description': 'Crear un archivo'},
        'description': 'Crear un archivo',
        'permission_suggestions': [{'type': 'addRules', 'behavior': 'allow',
                                    'destination': 'localSettings',
                                    'rules': [{'toolName': 'Bash', 'ruleContent': 'touch:*'}]}]}})
    for line in sys.stdin:
        message = json.loads(line)
        if message.get('type') == 'control_response' and \
                message['response'].get('request_id') == request_id:
            return message['response']['response'].get('behavior') == 'allow'
    return False


for line in sys.stdin:
    message = json.loads(line)
    if message.get('type') == 'control_request':
        out({'type': 'control_response',
             'response': {'subtype': 'success', 'request_id': message['request_id'], 'response': {}}})
        continue
    if message.get('type') != 'user':
        continue
    out({'type': 'system', 'subtype': 'init', 'session_id': session})
    content = message['message']['content']
    blocks = content if isinstance(content, list) else [{'type': 'text', 'text': content}]
    text = ' '.join(b.get('text', '') for b in blocks if b.get('type') == 'text')
    images = sum(b.get('type') == 'image' for b in blocks)

    if 'PERMISO' in text:
        allowed = ask_permission()
        out({'type': 'assistant', 'session_id': session, 'parent_tool_use_id': None,
             'message': {'role': 'assistant', 'content': [
                 {'type': 'tool_use', 'id': 'toolu_1', 'name': 'Bash',
                  'input': {'command': 'touch /tmp/claude-lens-test'}}]}})
        out({'type': 'user', 'session_id': session, 'parent_tool_use_id': None,
             'message': {'role': 'user', 'content': [
                 {'type': 'tool_result', 'tool_use_id': 'toolu_1', 'is_error': not allowed,
                  'content': 'hecho' if allowed else 'El usuario denegó este permiso.'}]}})
        reply = 'permitido' if allowed else 'denegado'
    elif text == 'HISTORIA':
        reply = 'historia: ' + ' | '.join(history())
    elif text.startswith('DECÍ:'):
        reply = text[len('DECÍ:'):]
    else:
        reply = f'eco ({images} imágenes): {text}'
    history(add=text)
    text_reply(reply)
    out({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': reply,
         'session_id': session})
