"""How Claude Code tool use is displayed and stored."""

import json


def tool_detail(name, data):
    """Text describing what a tool wants to do (command, file, URL…)."""
    if name == 'Bash':
        return data.get('command', '')
    path = data.get('file_path') or data.get('notebook_path') or data.get('path')
    if name == 'Edit' and path and 'diff' in data:  # Codex reports a unified diff
        return f"{path}\n{data['diff'][:1200]}"
    if name == 'Edit' and path:
        return f"{path}\n− {data.get('old_string', '')[:400]}\n+ {data.get('new_string', '')[:400]}"
    if name == 'Write' and path:
        return f"{path}\n{data.get('content', '')[:600]}"
    for key in ('url', 'query', 'pattern'):
        if data.get(key):
            return f'{data[key]}' + (f'\n{path}' if path else '')
    if path:
        return path
    return json.dumps(data, ensure_ascii=False, indent=1)[:600]


def tool_result_text(content):
    """The text of a tool_result, which may be a string or a list of blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(b.get('text', '') for b in content if isinstance(b, dict))
    return ''


def clip(value, limit=4000):
    """Shorten long texts (e.g. the content of a Write) before storing them."""
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + '…'
    if isinstance(value, dict):
        return {k: clip(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        return [clip(v, limit) for v in value]
    return value
