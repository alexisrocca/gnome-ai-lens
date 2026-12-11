#!/usr/bin/env python3
"""Stand-in for `codex app-server` (JSON-RPC over stdio).

Reproduces what the real Codex app server does in the parts GNOME AI Lens uses
(checked against codex-cli 0.174), with no network and no cost:

- initialize, account/rateLimits/read, thread/start and thread/resume (a missing
  thread fails like the real one: "no rollout found for thread id …").
- turn/start replies "echo (N images): <text>" in two deltas, or the text verbatim
  if it starts with SAY:. HISTORY replies with the thread's previous messages.
- If the text contains PERMISSION, it runs `touch` after asking for approval and
  replies according to the decision; with SLOW it waits for turn/interrupt.
- THINK streams a reasoning summary before replying; PLAN updates the turn plan.
- model/list offers two models.
- `codex exec` (a title, conversation/titles.py) writes the first three words of the
  message, in bold, to the file of --output-last-message.
- After each reply: thread/tokenUsage/updated (more tokens with each message) and
  account/rateLimits/updated.
- FAKE_CODEX_LOG=<file> records every message received (one JSON line) and stores
  each thread's messages in <file>.threads.json, so thread/resume remembers them.
"""

import json
import os
import sys
import uuid

MISSING_THREAD = '00000000-0000-0000-0000-000000000000'
CONTEXT_WINDOW = 258_400
RESETS_AT = 2_000_000_000  # 2033: never passes during the tests
LOG = os.environ.get('FAKE_CODEX_LOG', '')
STATE = LOG and LOG + '.threads.json'
server_ids = iter(range(1000))


def out(message):
    print(json.dumps(message), flush=True)


def notify(method, params):
    out({'method': method, 'params': params})


def threads():
    try:
        with open(STATE) as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def remember(thread_id, text):
    if STATE:
        data = threads()
        data.setdefault(thread_id, []).append(text)
        with open(STATE, 'w') as file:
            json.dump(data, file)


def rate_limits(used):
    return {'limitId': 'codex', 'planType': 'plus', 'rateLimitReachedType': None,
            'primary': {'usedPercent': 10 + used, 'windowDurationMins': 300, 'resetsAt': RESETS_AT},
            'secondary': {'usedPercent': 30, 'windowDurationMins': 10080, 'resetsAt': RESETS_AT}}


def thread_result(thread_id):
    return {'thread': {'id': thread_id, 'status': {'type': 'idle'}},
            'model': 'gpt-fake', 'reasoningEffort': 'medium'}


def item(kind, item_id, **fields):
    return {'type': kind, 'id': item_id, **fields}


def turn(thread_id, turn_id, text, images):
    """The notifications of a turn. Yields ('approval', request) or ('interrupt', None)
    to wait for the client; receives its answer."""
    status = 'completed'
    notify('turn/started', {'threadId': thread_id, 'turn': {'id': turn_id, 'status': 'inProgress'}})
    if 'PERMISSION' in text:
        command = item('commandExecution', 'exec-1', command="/usr/bin/bash -lc 'touch /tmp/x'",
                       commandActions=[{'type': 'unknown', 'command': 'touch /tmp/x'}],
                       status='inProgress', aggregatedOutput=None, exitCode=None)
        notify('item/started', {'threadId': thread_id, 'turnId': turn_id, 'item': command})
        decision = yield 'approval', {
            'threadId': thread_id, 'turnId': turn_id, 'itemId': 'exec-1',
            'reason': 'Create a file', 'command': command['command'],
            'commandActions': command['commandActions']}
        notify('serverRequest/resolved', {'threadId': thread_id, 'requestId': 0})
        allowed = decision in ('accept', 'acceptForSession')
        command.update(status='completed' if allowed else 'declined',
                       aggregatedOutput='hecho' if allowed else None, exitCode=0 if allowed else None)
        notify('item/completed', {'threadId': thread_id, 'turnId': turn_id, 'item': command})
        reply = f'allowed ({decision})' if allowed else 'denied'
    elif 'SLOW' in text:
        yield 'interrupt', None
        status, reply = 'interrupted', None
    elif text == 'THINK':
        reasoning = item('reasoning', f'rs-{turn_id}', summary=[], content=[])
        notify('item/started', {'threadId': thread_id, 'turnId': turn_id, 'item': reasoning})
        for chunk in ('**Looking** at it', ' carefully.'):
            notify('item/reasoning/summaryTextDelta', {'threadId': thread_id, 'turnId': turn_id,
                                                       'itemId': reasoning['id'], 'delta': chunk,
                                                       'summaryIndex': 0})
        notify('item/completed', {'threadId': thread_id, 'turnId': turn_id,
                                  'item': dict(reasoning, summary=['**Looking** at it carefully.'])})
        reply = 'thought'
    elif text == 'PLAN':
        notify('turn/plan/updated', {'threadId': thread_id, 'turnId': turn_id, 'explanation': None,
                                     'plan': [{'step': 'Inspect', 'status': 'completed'},
                                              {'step': 'Fix', 'status': 'inProgress'}]})
        reply = 'planned'
    elif text == 'HISTORY':
        reply = 'history: ' + ' | '.join(threads().get(thread_id, []))
    elif text.startswith('SAY:'):
        reply = text[len('SAY:'):]
    else:
        reply = f'echo ({images} images): {text}'
    remember(thread_id, text)
    if reply is not None:
        message = item('agentMessage', f'msg-{turn_id}', text='', phase='final_answer')
        notify('item/started', {'threadId': thread_id, 'turnId': turn_id, 'item': message})
        half = len(reply) // 2
        for chunk in (reply[:half], reply[half:]):
            notify('item/agentMessage/delta', {'threadId': thread_id, 'turnId': turn_id,
                                               'itemId': message['id'], 'delta': chunk})
        notify('item/completed', {'threadId': thread_id, 'turnId': turn_id,
                                  'item': dict(message, text=reply)})
    count = len(threads().get(thread_id, []))
    notify('thread/tokenUsage/updated', {'threadId': thread_id, 'turnId': turn_id, 'tokenUsage': {
        'last': {'totalTokens': 20_000 + 1_000 * count},
        'total': {'totalTokens': 50_000 * count}, 'modelContextWindow': CONTEXT_WINDOW}})
    notify('account/rateLimits/updated', {'rateLimits': rate_limits(count)})
    notify('turn/completed', {'threadId': thread_id, 'turn': {
        'id': turn_id, 'status': status, 'error': None, 'items': []}})


def title(argv):
    """`codex exec` for a title (conversation/titles.py): the answer goes to the file of
    --output-last-message."""
    prompt = sys.stdin.read()
    message = prompt.split('<mensaje>\n', 1)[-1].split('\n', 1)[0]
    with open(argv[argv.index('--output-last-message') + 1], 'w') as file:
        file.write(f"**{' '.join(message.split()[:3])}**\n")


def main():
    current = None   # (generator, what it waits for, server request id)
    for line in sys.stdin:
        message = json.loads(line)
        if LOG:
            with open(LOG, 'a') as log:
                log.write(json.dumps(message) + '\n')
        method, params, request_id = message.get('method'), message.get('params'), message.get('id')
        answer = None
        if method is None and current and current[1] == 'approval' and request_id == current[2]:
            answer = (message.get('result') or {}).get('decision')
        elif method == 'turn/interrupt':
            out({'id': request_id, 'result': {}})
            if current and current[1] == 'interrupt':
                answer = 'interrupt'
            else:
                continue
        elif method == 'initialize':
            out({'id': request_id, 'result': {'userAgent': 'fake-codex/0', 'platformOs': 'linux'}})
            continue
        elif method == 'model/list':
            out({'id': request_id, 'result': {'data': [
                {'id': 'gpt-fast', 'displayName': 'GPT Fast', 'hidden': False, 'isDefault': True},
                {'id': 'gpt-deep', 'displayName': 'GPT Deep', 'hidden': False},
                {'id': 'gpt-old', 'displayName': 'GPT Old', 'hidden': True}]}})
            continue
        elif method == 'account/rateLimits/read':
            out({'id': request_id, 'result': {'rateLimits': rate_limits(0)}})
            continue
        elif method == 'thread/start':
            out({'id': request_id, 'result': thread_result(str(uuid.uuid4()))})
            continue
        elif method == 'thread/resume':
            thread_id = params['threadId']
            if thread_id == MISSING_THREAD:
                out({'id': request_id, 'error': {
                    'code': -32600, 'message': f'no rollout found for thread id {thread_id}'}})
            else:
                out({'id': request_id, 'result': thread_result(thread_id)})
            continue
        elif method == 'turn/start':
            turn_id = str(uuid.uuid4())
            out({'id': request_id, 'result': {'turn': {'id': turn_id, 'status': 'inProgress'}}})
            inputs = params['input']
            text = ' '.join(i['text'] for i in inputs if i['type'] == 'text')
            images = sum(i['type'] == 'image' and i['url'].startswith('data:image/png;base64,')
                         for i in inputs)
            current = (turn(params['threadId'], turn_id, text, images), None, None)
        elif request_id is not None and method is not None:
            out({'id': request_id, 'error': {'code': -32601, 'message': f'unknown {method}'}})
            continue
        else:
            continue
        generator = current[0]
        try:
            wait, request = generator.send(answer) if current[1] else next(generator)
        except StopIteration:
            current = None
            continue
        server_id = None
        if wait == 'approval':
            server_id = next(server_ids)
            out({'id': server_id, 'method': 'item/commandExecution/requestApproval',
                 'params': request})
        current = (generator, wait, server_id)


if sys.argv[1:2] == ['exec']:
    title(sys.argv)
else:
    main()
