"""Claude Code message format in stream-json mode (one JSON line per message).

    → user                                   user message
    ← system/init, stream_event, assistant,  response events
      user (tool_result), result
    ← control_request can_use_tool           permission request
    → control_response allow | deny          user's answer
    → control_request initialize | interrupt
    → control_request get_context_usage      context window usage
    → control_request get_settings           effective settings (e.g. effort)
    → control_request apply_flag_settings    change settings live (e.g. effort)
    ← control_response                       answer to our control requests
    ← rate_limit_event                       plan usage limits after each request

Pure functions only: build outgoing messages and interpret incoming ones.
"""

from __future__ import annotations

import base64
import uuid

MISSING_SESSION = 'No conversation found'
DENIED_MESSAGE = 'El usuario denegó este permiso.'

Content = list[dict]  # content blocks of a message (text, image)


def text_block(text: str) -> dict:
    return {'type': 'text', 'text': text}


def image_block(png: bytes) -> dict:
    return {'type': 'image',
            'source': {'type': 'base64', 'media_type': 'image/png',
                       'data': base64.b64encode(png).decode()}}


def user_message(content: Content, session_id: str | None) -> dict:
    return {'type': 'user', 'message': {'role': 'user', 'content': content},
            'parent_tool_use_id': None, 'session_id': session_id or ''}


def control_request(request: dict) -> dict:
    return {'type': 'control_request', 'request_id': str(uuid.uuid4()), 'request': request}


def context_usage_request() -> dict:
    return {'subtype': 'get_context_usage', 'detail': 'summary'}


def settings_request() -> dict:
    return {'subtype': 'get_settings'}


def effort_request(level: str | None) -> dict:
    """Change the effort level of the running process; None returns to the model's default."""
    return {'subtype': 'apply_flag_settings', 'settings': {'effortLevel': level}}


def permission_response(request_id: str, allow: bool, tool_input: dict,
                        rules: list[dict] | None = None) -> dict:
    """Answer to a can_use_tool request. "Always allow" rules apply to this session
    only: they are never written to the user's Claude Code settings."""
    if allow:
        response = {'behavior': 'allow', 'updatedInput': tool_input}
        if rules:
            response['updatedPermissions'] = [dict(rule, destination='session') for rule in rules]
    else:
        response = {'behavior': 'deny', 'message': DENIED_MESSAGE}
    return {'type': 'control_response',
            'response': {'subtype': 'success', 'request_id': request_id, 'response': response}}


def error_response(request_id: str, message: str) -> dict:
    return {'type': 'control_response',
            'response': {'subtype': 'error', 'request_id': request_id, 'error': message}}


def is_missing_session(message: str | None) -> bool:
    """Did it fail because the --resume session no longer exists?"""
    return MISSING_SESSION in (message or '')


def result_failed(event: dict) -> bool:
    return bool(event.get('is_error')) or event.get('subtype') != 'success'


def result_detail(event: dict) -> str:
    """The reason a result failed, as text."""
    return str(event.get('result') or ', '.join(event.get('errors') or []) or event.get('subtype'))
