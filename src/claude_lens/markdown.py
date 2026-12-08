"""Markdown simple → markup de Pango (lo que entiende Gtk.Label).

No es un parser completo: cubre lo que Claude usa en respuestas cortas
(negrita, itálica, `código`, links, títulos, listas, citas y bloques ```).
"""

import re

from gi.repository import GLib

_INLINE_CODE = re.compile(r'`([^`\n]+)`')
_BOLD = re.compile(r'\*\*(.+?)\*\*')
_ITALIC = re.compile(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])')
_LINK = re.compile(r'\[([^\]\n]+)\]\(([^)\s]+)\)')
_HEADING = re.compile(r'^(#{1,6})\s+(.*)$')
_BULLET = re.compile(r'^(\s*)[-*+]\s+(.*)$')
_RULE = re.compile(r'\s*([-*_])\1{2,}\s*')
_TABLE = re.compile(r'((?:^\|.*\|\s*$\n?)+)', re.M)
# Marcadores de uso privado: GLib corta los strings en NUL.
_CODE_START, _CODE_END = '', ''


def inline_markup(text):
    codes = []

    def keep_code(match):
        codes.append(match.group(1))
        return f'{_CODE_START}{len(codes) - 1}{_CODE_END}'

    text = _INLINE_CODE.sub(keep_code, text)
    text = GLib.markup_escape_text(text)
    text = _LINK.sub(r'<a href="\2">\1</a>', text)
    text = _BOLD.sub(r'<b>\1</b>', text)
    text = _ITALIC.sub(r'<i>\1</i>', text)
    return re.sub(f'{_CODE_START}(\\d+){_CODE_END}',
                  lambda m: f'<tt>{GLib.markup_escape_text(codes[int(m.group(1))])}</tt>', text)


def text_markup(text):
    lines = []
    for line in text.split('\n'):
        heading = _HEADING.match(line)
        bullet = _BULLET.match(line)
        if heading:
            lines.append(f'<b>{inline_markup(heading.group(2))}</b>')
        elif bullet:
            indent = '    ' * (len(bullet.group(1)) // 2)
            lines.append(f'{indent}•  {inline_markup(bullet.group(2))}')
        elif line.startswith('> '):
            lines.append(f'<i>{inline_markup(line[2:])}</i>')
        elif _RULE.fullmatch(line):
            lines.append('―――')
        else:
            lines.append(inline_markup(line))
    return '\n'.join(lines)


def markdown_blocks(text):
    """[('text'|'code', contenido)]. Los bloques ``` y las tablas van como código.

    Un bloque ``` sin cerrar (la respuesta todavía está llegando) también es código.
    """
    blocks, prose, code, in_fence = [], [], [], False

    def flush_prose():
        joined = '\n'.join(prose).strip('\n')
        for chunk in _TABLE.split(joined) if joined else []:
            if chunk.strip():
                kind = 'code' if chunk.lstrip().startswith('|') else 'text'
                blocks.append((kind, chunk.strip('\n')))
        prose.clear()

    for line in text.split('\n'):
        if line.lstrip().startswith('```'):
            if in_fence:
                blocks.append(('code', '\n'.join(code)))
                code.clear()
            else:
                flush_prose()
            in_fence = not in_fence
            continue
        (code if in_fence else prose).append(line)
    if in_fence:
        blocks.append(('code', '\n'.join(code)))
    flush_prose()
    return blocks
