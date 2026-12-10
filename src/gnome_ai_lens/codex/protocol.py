"""Codex app-server messages (JSON-RPC, one JSON line per message) and how they map
onto the Claude Code events the rest of the app understands.

    → initialize, initialized                handshake
    → account/rateLimits/read                plan usage limits right away
    → thread/start | thread/resume           a conversation (thread id = session id)
    → turn/start, turn/interrupt             a user message, stopping it
    ← item/started, item/agentMessage/delta, response items: text, commands, edits…
      item/completed, turn/completed
    ← item/commandExecution/requestApproval  permission requests (server → client)
      item/fileChange/requestApproval
    ← serverRequest/resolved                 a request no longer needs an answer
    ← thread/tokenUsage/updated              context window usage
    ← account/rateLimits/updated             plan usage limits

Pure functions only: build outgoing messages and translate incoming ones.
"""

from __future__ import annotations

import re

from ..claude import protocol as claude

APPROVALS = ('item/commandExecution/requestApproval', 'item/fileChange/requestApproval')
UNSUPPORTED = 'No soportado por GNOME AI Lens'
METHOD_NOT_FOUND = -32601

# Codex's reasoning effort levels (turn/start effort), from least to most thinking.
EFFORT_LEVELS = ('low', 'medium', 'high', 'xhigh', 'max', 'ultra')

# Usage window length in minutes -> the window names Claude Code uses.
_WINDOWS = {300: 'five_hour', 10080: 'seven_day'}
# bash -lc '<command>', as Codex wraps the commands it runs.
_SHELL_WRAPPER = re.compile(r"^\S*/?(?:ba|z)?sh -l?c '(.*)'$", re.DOTALL)


# --- outgoing

def request(request_id: int, method: str, params: dict | None) -> dict:
    return {'id': request_id, 'method': method, 'params': params}


def notification(method: str) -> dict:
    return {'method': method}


def result(request_id, value: dict) -> dict:
    return {'id': request_id, 'result': value}


def error(request_id, message: str, code: int = METHOD_NOT_FOUND) -> dict:
    return {'id': request_id, 'error': {'code': code, 'message': message}}


def initialize(version: str) -> dict:
    return {'clientInfo': {'name': 'gnome-ai-lens', 'title': 'GNOME AI Lens', 'version': version}}


def thread_params(config: dict, workdir: str, instructions: str) -> dict:
    """For thread/start and thread/resume. Commands run in a read-only sandbox; anything
    that needs more (writing files, the network) asks for permission in the window,
    regardless of the user's Codex settings."""
    params = {'cwd': workdir, 'approvalPolicy': 'on-request', 'sandbox': 'read-only',
              'developerInstructions': instructions}
    if config.get('codex_model'):
        params['model'] = config['codex_model']
    return params


def user_input(content: claude.Content) -> list[dict]:
    """Claude Code content blocks (text, base64 PNG) as Codex user input."""
    items = []
    for block in content:
        if block.get('type') == 'text':
            items.append({'type': 'text', 'text': block['text']})
        elif block.get('type') == 'image':
            source = block['source']
            items.append({'type': 'image',
                          'url': f"data:{source['media_type']};base64,{source['data']}"})
    return items


def decision(allow: bool, rules: list | None) -> dict:
    """Answer to an approval request; "always allow" lasts for this session only."""
    if not allow:
        return {'decision': 'decline'}
    return {'decision': 'acceptForSession' if rules else 'accept'}


# --- incoming

def command_text(data: dict) -> str:
    """The command as the user would type it, without Codex's shell wrapper."""
    actions = [a.get('command') for a in data.get('commandActions') or [] if a.get('command')]
    if len(actions) == 1:
        return actions[0]
    command = data.get('command') or ''
    match = _SHELL_WRAPPER.match(command)
    return match.group(1) if match else command


def changes_text(changes: list[dict]) -> tuple[str, str]:
    """(paths, diff) of a fileChange item."""
    paths = ', '.join(change.get('path', '') for change in changes)
    diff = '\n'.join(change.get('diff', '') for change in changes)
    return paths, diff


def tool_use(item: dict) -> tuple[str, dict] | None:
    """(tool name, input) for an item that is a tool use, in Claude Code's terms so it
    is displayed the same way; None for anything else."""
    kind = item.get('type')
    if kind == 'commandExecution':
        return 'Bash', {'command': command_text(item)}
    if kind == 'fileChange':
        paths, diff = changes_text(item.get('changes') or [])
        return 'Edit', {'file_path': paths, 'diff': diff}
    if kind == 'webSearch':
        action = item.get('action') or {}
        if action.get('type') == 'openPage' and action.get('url'):
            return 'WebFetch', {'url': action['url']}
        return 'WebSearch', {'query': item.get('query') or action.get('query') or ''}
    if kind == 'mcpToolCall':
        return f"{item.get('server')}.{item.get('tool')}", item.get('arguments') or {}
    if kind == 'dynamicToolCall':
        return str(item.get('tool')), item.get('arguments') or {}
    return None


def tool_output(item: dict) -> tuple[str, bool]:
    """(output, failed) of a completed tool use item."""
    status = item.get('status')
    failed = status in ('failed', 'declined') or bool(item.get('error'))
    kind = item.get('type')
    if status == 'declined':
        return 'Denegado.', True
    if kind == 'commandExecution':
        failed = failed or item.get('exitCode') not in (0, None)
        return item.get('aggregatedOutput') or '', failed
    if kind == 'mcpToolCall':
        if item.get('error'):
            return str((item['error'] or {}).get('message') or item['error']), True
        blocks = (item.get('result') or {}).get('content') or []
        return '\n'.join(b.get('text', '') for b in blocks if isinstance(b, dict)), failed
    if kind == 'dynamicToolCall':
        blocks = item.get('contentItems') or []
        return '\n'.join(b.get('text', '') for b in blocks if isinstance(b, dict)), \
            failed or item.get('success') is False
    if kind == 'fileChange':
        return ('' if failed else 'Cambios aplicados.'), failed
    return '', failed


def tool_events(item: dict, started: bool) -> list[dict]:
    """Claude Code events for a tool use item: assistant tool_use when it starts and a
    user tool_result when it ends."""
    use = tool_use(item)
    if use is None:
        return []
    if started:
        name, tool_input = use
        return [{'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': item['id'], 'name': name, 'input': tool_input}]}}]
    output, failed = tool_output(item)
    return [{'type': 'user', 'message': {'content': [
        {'type': 'tool_result', 'tool_use_id': item['id'], 'content': output,
         'is_error': failed}]}}]


PLAN_STATES = {'pending': 'pending', 'inProgress': 'in_progress', 'completed': 'completed'}


def plan_events(params: dict, plan_id: str) -> list[dict]:
    """turn/plan/updated as a Claude Code TodoWrite (a tool use and its result), so the
    plan is displayed as the same checklist."""
    todos = [{'content': step.get('step', ''), 'status': PLAN_STATES.get(step.get('status'), 'pending')}
             for step in params.get('plan') or [] if isinstance(step, dict)]
    if not todos:
        return []
    return [{'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'id': plan_id, 'name': 'TodoWrite', 'input': {'todos': todos}}]}},
            {'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': plan_id, 'content': params.get('explanation') or '',
                 'is_error': False}]}}]


def models_event(result: dict | None) -> dict | None:
    """model/list as a 'models' system event: [(id, display name)], visible ones only."""
    models = [(m.get('id') or m.get('model'), m.get('displayName') or m.get('id'))
              for m in (result or {}).get('data') or [] if not m.get('hidden')]
    models = [(model_id, name) for model_id, name in models if model_id]
    return {'type': 'system', 'subtype': 'models', 'models': models} if models else None


def permission_request(method: str, params: dict, item: dict | None) -> dict:
    """An approval request as a Claude Code can_use_tool request. item: the tool use
    item it is about, if it already started."""
    if method == 'item/fileChange/requestApproval':
        paths, diff = changes_text((item or {}).get('changes') or [])
        tool_input = {'file_path': paths or params.get('grantRoot') or '', 'diff': diff}
        name = 'Edit'
    else:
        tool_input = {'command': command_text(params)}
        name = 'Bash'
    return {'subtype': 'can_use_tool', 'tool_name': name, 'input': tool_input,
            'description': params.get('reason'),
            'permission_suggestions': [{'type': 'session'}]}


def context_usage(token_usage: dict) -> dict | None:
    """thread/tokenUsage/updated as a get_context_usage answer: what the last request
    sent and received is what the next one will carry."""
    last = (token_usage or {}).get('last') or {}
    window = (token_usage or {}).get('modelContextWindow')
    if not isinstance(last.get('totalTokens'), int) or not isinstance(window, int):
        return None
    return {'totalTokens': last['totalTokens'], 'maxTokens': window}


def rate_limit_event(rate_limits: dict) -> dict:
    """Codex's rate limits as a Claude Code rate_limit_event."""
    windows = {}
    reached = (rate_limits or {}).get('rateLimitReachedType')
    for key in ('primary', 'secondary'):
        window = (rate_limits or {}).get(key)
        if not isinstance(window, dict):
            continue
        minutes = window.get('windowDurationMins')
        name = _WINDOWS.get(minutes) or (f'{minutes // 60} h' if minutes else key)
        used = window.get('usedPercent')
        windows[name] = {
            'utilization': used / 100 if isinstance(used, (int, float)) else None,
            'resetsAt': window.get('resetsAt'),
            'status': 'rejected' if reached and isinstance(used, (int, float)) and used >= 100
            else 'allowed'}
    return {'type': 'rate_limit_event', 'rate_limit_info': {'unifiedWindows': windows}}


def turn_result(turn: dict, last_error: str | None) -> dict:
    """turn/completed as a Claude Code result event."""
    status = turn.get('status')
    if status == 'completed':
        return {'type': 'result', 'subtype': 'success', 'is_error': False}
    message = ((turn.get('error') or {}).get('message') or last_error
               or ('Interrumpido.' if status == 'interrupted' else f'Turno {status}.'))
    return {'type': 'result', 'subtype': 'error_during_execution', 'is_error': True,
            'result': message}


def failure(message: str) -> dict:
    """A request that failed before the turn began, as a Claude Code result event."""
    return {'type': 'result', 'subtype': 'error_during_execution', 'is_error': True,
            'result': message}


def is_missing_thread(message: str | None) -> bool:
    """Did thread/resume fail because the thread no longer exists?"""
    return 'no rollout found' in (message or '')
