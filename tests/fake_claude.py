#!/usr/bin/env python3
"""Stand-in for `claude -p --input-format stream-json --output-format stream-json`.

Reproduces what the real Claude Code does in the parts GNOME AI Lens uses, with no
network and no cost:

- Replies "echo (N images): <text>" to each message, or the text verbatim if it
  starts with SAY: (to test how replies are displayed).
- If the text contains PERMISSION, it asks permission for a Bash command and
  replies according to the decision.
- STEPS runs three tools in a row (Read, Grep and a failing Bash) and then replies.
- THINK streams a thinking block before replying; TODO writes a task list (TodoWrite);
  EDIT edits a file (Edit); PICTURE reads an image (a tool result with an image).
- FLAKY fails the first time it is sent in a session and works when sent again.
- With --resume <MISSING_SESSION> it fails like the real one: "No conversation found".
- Answers get_context_usage (more tokens with each message), get_settings and
  apply_flag_settings (effortLevel; the default is "high", or --effort), and sends
  a rate_limit_event before each reply.
- With --no-session-persistence (a title, conversation/titles.py) it answers once in
  plain text: "Título: «<the first three words of the message>»." (to be cleaned up).
- FAKE_CLAUDE_LOG=<file> records the arguments of each run (one JSON line) and
  stores each session's messages in <file>.sessions.json, so --resume remembers
  earlier messages like the real one: HISTORY replies with the session's previous messages.
"""

import json
import os
import sys
import uuid

MISSING_SESSION = '00000000-0000-0000-0000-000000000000'
args = sys.argv[1:]
if '--no-session-persistence' in args:
    prompt = sys.stdin.read()
    message = prompt.split('<mensaje>\n', 1)[-1].split('\n', 1)[0]
    print(f"Título: «{' '.join(message.split()[:3])}».")
    sys.exit(0)
if os.environ.get('FAKE_CLAUDE_LOG'):
    with open(os.environ['FAKE_CLAUDE_LOG'], 'a') as log:
        log.write(json.dumps(args) + '\n')
resume = args[args.index('--resume') + 1] if '--resume' in args else None
session = resume or str(uuid.uuid4())
launch_effort = args[args.index('--effort') + 1] if '--effort' in args else None
effort = launch_effort or 'high'
CONTEXT_LIMIT = 200_000
RESETS_AT = 2_000_000_000  # 2033: never passes during the tests


STATE = os.environ.get('FAKE_CLAUDE_LOG', '') and os.environ['FAKE_CLAUDE_LOG'] + '.sessions.json'


def history(add=None):
    """This session's previous messages; with add, also appends it."""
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


PIXEL_PNG = ('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ'
             'AAAABJRU5ErkJggg==')


def tool(tool_id, name, tool_input, output, failed=False):
    """A tool use and its result (output: text or a list of content blocks)."""
    out({'type': 'assistant', 'session_id': session, 'parent_tool_use_id': None,
         'message': {'role': 'assistant', 'content': [
             {'type': 'tool_use', 'id': tool_id, 'name': name, 'input': tool_input}]}})
    out({'type': 'user', 'session_id': session, 'parent_tool_use_id': None,
         'message': {'role': 'user', 'content': [
             {'type': 'tool_result', 'tool_use_id': tool_id, 'is_error': failed, 'content': output}]}})


def thinking(text):
    out({'type': 'stream_event', 'session_id': session, 'parent_tool_use_id': None,
         'event': {'type': 'content_block_start', 'index': 0,
                   'content_block': {'type': 'thinking', 'thinking': ''}}})
    for chunk in (text[:10], text[10:]):
        out({'type': 'stream_event', 'session_id': session, 'parent_tool_use_id': None,
             'event': {'type': 'content_block_delta', 'index': 0,
                       'delta': {'type': 'thinking_delta', 'thinking': chunk}}})
    out({'type': 'stream_event', 'session_id': session, 'parent_tool_use_id': None,
         'event': {'type': 'content_block_stop', 'index': 0}})


def ask_permission():
    """Asks permission for a Bash command; returns True if the user allowed it."""
    request_id = str(uuid.uuid4())
    out({'type': 'control_request', 'request_id': request_id, 'request': {
        'subtype': 'can_use_tool', 'tool_name': 'Bash', 'display_name': 'Bash',
        'input': {'command': 'touch /tmp/gnome-ai-lens-test', 'description': 'Create a file'},
        'description': 'Create a file',
        'permission_suggestions': [{'type': 'addRules', 'behavior': 'allow',
                                    'destination': 'localSettings',
                                    'rules': [{'toolName': 'Bash', 'ruleContent': 'touch:*'}]}]}})
    for line in sys.stdin:
        message = json.loads(line)
        if message.get('type') == 'control_response' and \
                message['response'].get('request_id') == request_id:
            return message['response']['response'].get('behavior') == 'allow'
    return False


def control_answer(request):
    global effort
    subtype = request.get('subtype')
    if subtype == 'get_context_usage':
        return {'totalTokens': 20_000 + 1_000 * len(history()), 'maxTokens': CONTEXT_LIMIT}
    if subtype == 'get_settings':
        return {'applied': {'effort': effort}}
    if subtype == 'apply_flag_settings' and 'effortLevel' in request.get('settings', {}):
        effort = request['settings']['effortLevel'] or launch_effort or 'high'
    return {}


def rate_limit_event():
    used = len(history())
    out({'type': 'rate_limit_event', 'session_id': session, 'rate_limit_info': {
        'status': 'allowed', 'resetsAt': RESETS_AT, 'rateLimitType': 'five_hour',
        'unifiedWindows': {
            'seven_day': {'utilization': 0.2, 'resetsAt': RESETS_AT, 'status': 'allowed'},
            'five_hour': {'utilization': round(0.5 + 0.01 * used, 2), 'resetsAt': RESETS_AT,
                          'status': 'allowed'}}}})


for line in sys.stdin:
    message = json.loads(line)
    if message.get('type') == 'control_request':
        out({'type': 'control_response',
             'response': {'subtype': 'success', 'request_id': message['request_id'],
                          'response': control_answer(message['request'])}})
        continue
    if message.get('type') != 'user':
        continue
    out({'type': 'system', 'subtype': 'init', 'session_id': session})
    rate_limit_event()
    content = message['message']['content']
    blocks = content if isinstance(content, list) else [{'type': 'text', 'text': content}]
    text = ' '.join(b.get('text', '') for b in blocks if b.get('type') == 'text')
    images = sum(b.get('type') == 'image' for b in blocks)

    if 'PERMISSION' in text:
        allowed = ask_permission()
        out({'type': 'assistant', 'session_id': session, 'parent_tool_use_id': None,
             'message': {'role': 'assistant', 'content': [
                 {'type': 'tool_use', 'id': 'toolu_1', 'name': 'Bash',
                  'input': {'command': 'touch /tmp/gnome-ai-lens-test'}}]}})
        out({'type': 'user', 'session_id': session, 'parent_tool_use_id': None,
             'message': {'role': 'user', 'content': [
                 {'type': 'tool_result', 'tool_use_id': 'toolu_1', 'is_error': not allowed,
                  'content': 'hecho' if allowed else 'The user denied this permission.'}]}})
        reply = 'allowed' if allowed else 'denied'
    elif text == 'THINK':
        thinking('First I look at the screen.\nThen I answer.')
        reply = 'thought'
    elif text == 'TODO':
        tool('toolu_todo', 'TodoWrite', {'todos': [
            {'content': 'Read the logs', 'status': 'completed', 'activeForm': 'Reading the logs'},
            {'content': 'Fix the bug', 'status': 'in_progress', 'activeForm': 'Fixing the bug'},
            {'content': 'Run the tests', 'status': 'pending', 'activeForm': 'Running the tests'}]},
             'Todos have been modified successfully')
        reply = 'planned'
    elif text == 'EDIT':
        tool('toolu_edit', 'Edit', {'file_path': '/tmp/app.py', 'old_string': 'x = 1\ny = 2',
                                    'new_string': 'x = 1\ny = 3'}, 'The file has been updated.')
        reply = 'edited'
    elif text == 'PICTURE':
        tool('toolu_pic', 'Read', {'file_path': '/tmp/pixel.png'}, [
            {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': PIXEL_PNG}}])
        reply = 'seen'
    elif text == 'FLAKY' and 'FLAKY' not in history():
        history(add='FLAKY')
        out({'type': 'result', 'subtype': 'error_during_execution', 'is_error': True,
             'session_id': session, 'errors': ['Overloaded']})
        continue
    elif text == 'FLAKY':
        reply = 'recovered'
    elif text == 'STEPS':
        steps = [('Read', {'file_path': '/etc/hostname'}, 'host', False),
                 ('Grep', {'pattern': 'TODO', 'path': '/tmp'}, 'a.py:1: TODO', False),
                 ('Bash', {'command': 'false'}, 'Exit code 1', True)]
        for number, (name, tool_input, output, failed) in enumerate(steps):
            out({'type': 'assistant', 'session_id': session, 'parent_tool_use_id': None,
                 'message': {'role': 'assistant', 'content': [
                     {'type': 'tool_use', 'id': f'toolu_s{number}', 'name': name, 'input': tool_input}]}})
            out({'type': 'user', 'session_id': session, 'parent_tool_use_id': None,
                 'message': {'role': 'user', 'content': [
                     {'type': 'tool_result', 'tool_use_id': f'toolu_s{number}', 'is_error': failed,
                      'content': output}]}})
        reply = 'three steps'
    elif text == 'HISTORY':
        reply = 'history: ' + ' | '.join(history())
    elif text.startswith('SAY:'):
        reply = text[len('SAY:'):]
    else:
        reply = f'echo ({images} images): {text}'
    history(add=text)
    text_reply(reply)
    out({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': reply,
         'session_id': session})
