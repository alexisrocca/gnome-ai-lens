"""How Claude Code tool use is displayed and stored."""

import json

# Tool name -> (what it does, in the chat's words; symbolic icon).
TOOLS = {
    'Bash': ('Ejecutar un comando', 'utilities-terminal-symbolic'),
    'BashOutput': ('Leer la salida de un comando', 'utilities-terminal-symbolic'),
    'KillShell': ('Detener un comando', 'utilities-terminal-symbolic'),
    'Read': ('Leer un archivo', 'text-x-generic-symbolic'),
    'Write': ('Crear un archivo', 'document-new-symbolic'),
    'Edit': ('Editar un archivo', 'document-edit-symbolic'),
    'MultiEdit': ('Editar un archivo', 'document-edit-symbolic'),
    'NotebookEdit': ('Editar un notebook', 'document-edit-symbolic'),
    'Glob': ('Buscar archivos', 'folder-open-symbolic'),
    'LS': ('Listar una carpeta', 'folder-open-symbolic'),
    'Grep': ('Buscar en archivos', 'edit-find-symbolic'),
    'WebFetch': ('Abrir una página', 'web-browser-symbolic'),
    'WebSearch': ('Buscar en la web', 'system-search-symbolic'),
    'TodoWrite': ('Actualizar la lista de tareas', 'view-list-bullet-symbolic'),
    'Task': ('Delegar en un subagente', 'system-run-symbolic'),
    'Agent': ('Delegar en un subagente', 'system-run-symbolic'),
}
DEFAULT_ICON = 'system-run-symbolic'


def tool_title(name):
    """What a tool does, for people: 'Ejecutar un comando'; MCP tools as 'tool (server)'."""
    if name in TOOLS:
        return TOOLS[name][0]
    if name.startswith('mcp__'):
        server, _, tool = name[5:].partition('__')
        return f'{tool or server} ({server})' if tool else server
    return name


def tool_icon(name):
    return TOOLS.get(name, ('', DEFAULT_ICON))[1]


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
