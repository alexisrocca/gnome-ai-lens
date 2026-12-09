"""Markdown simple → markup de Pango (lo que entiende Gtk.Label).

No es un parser completo: cubre lo que Claude usa en respuestas cortas
(negrita, itálica, `código`, links, títulos, listas, citas, bloques ```) y
fórmulas LaTeX: en bloque ($$…$$, \\[…\\], \\begin{…}) se dibujan aparte; dentro
del texto ($…$, \\(…\\)) se convierten a texto con subíndices y símbolos.
"""

import re

from gi.repository import GLib

from .latex import to_markup as latex_markup

_INLINE_CODE = re.compile(r'`([^`\n]+)`')
# $$…$$ y \(…\) dentro de una línea, o $…$ con la regla de Pandoc: el $ de apertura
# va pegado al contenido y el de cierre no va seguido de un dígito («$5 y $10» no es fórmula).
_INLINE_MATH = re.compile(r'\$\$(.+?)\$\$|\\\((.+?)\\\)'
                          r'|(?<![\\$\w])\$(?=[^\s$])(.+?)(?<=[^\s\\$])\$(?![\d$\w])')
_BOLD = re.compile(r'\*\*(.+?)\*\*')
_ITALIC = re.compile(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])')
_LINK = re.compile(r'\[([^\]\n]+)\]\(([^)\s]+)\)')
_HEADING = re.compile(r'^(#{1,6})\s+(.*)$')
_BULLET = re.compile(r'^(\s*)[-*+]\s+(.*)$')
_RULE = re.compile(r'\s*([-*_])\1{2,}\s*')
_TABLE = re.compile(r'((?:^\|.*\|\s*$\n?)+)', re.M)
_MATH_ENV = re.compile(r'\\begin\{(equation|align|aligned|gather|gathered|multline|split|'
                       r'cases|eqnarray|[pbBvV]?matrix)\*?\}')
# Marcadores de uso privado (GLib corta los strings en NUL).
_CODE = ('\ue000', '\ue001')
_MATH = ('\ue002', '\ue003')


def inline_markup(text):
    kept = {_CODE: [], _MATH: []}

    def keep(marks, value):
        kept[marks].append(value)
        return f'{marks[0]}{len(kept[marks]) - 1}{marks[1]}'

    text = _INLINE_CODE.sub(lambda m: keep(_CODE, m.group(1)), text)
    text = _INLINE_MATH.sub(lambda m: keep(_MATH, next(g for g in m.groups() if g)), text)
    text = GLib.markup_escape_text(text)
    text = _LINK.sub(r'<a href="\2">\1</a>', text)
    text = _BOLD.sub(r'<b>\1</b>', text)
    text = _ITALIC.sub(r'<i>\1</i>', text)
    text = re.sub(f'{_CODE[0]}(\\d+){_CODE[1]}',
                  lambda m: f'<tt>{GLib.markup_escape_text(kept[_CODE][int(m.group(1))])}</tt>', text)
    return re.sub(f'{_MATH[0]}(\\d+){_MATH[1]}',
                  lambda m: latex_markup(kept[_MATH][int(m.group(1))]), text)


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


def _math_opener(stripped):
    """Si la línea abre una fórmula en bloque: (contenido, cierre, el cierre es parte de
    la fórmula, desde dónde buscar el cierre). Si no, None."""
    if stripped.startswith('$$'):
        return stripped[2:], '$$', False, 0
    if stripped.startswith('\\['):
        return stripped[2:], '\\]', False, 0
    match = _MATH_ENV.match(stripped)
    if match:  # \begin{aligned}…\end{aligned}: los entornos quedan en la fórmula
        return stripped, '\\end{' + match.group(0)[len('\\begin{'):], True, match.end()
    return None


def markdown_blocks(text):
    """[(tipo, contenido)] con tipo 'text', 'code' o 'math'.

    Los bloques ``` y las tablas van como código. Un bloque ``` o una fórmula sin
    cerrar (la respuesta todavía está llegando) se muestran como código.
    """
    blocks, prose, body, raw = [], [], [], []
    mode = close = None  # mode: 'code' | 'math'
    keep_close = False

    def flush_prose():
        joined = '\n'.join(prose).strip('\n')
        for chunk in _TABLE.split(joined) if joined else []:
            if chunk.strip():
                kind = 'code' if chunk.lstrip().startswith('|') else 'text'
                blocks.append((kind, chunk.strip('\n')))
        prose.clear()

    def close_math(last_part):
        nonlocal mode
        body.append(last_part)
        blocks.append(('math', '\n'.join(body).strip()))
        body.clear()
        raw.clear()
        mode = None

    for line in text.split('\n'):
        stripped = line.strip()
        if mode == 'code':
            if stripped.startswith('```'):
                blocks.append(('code', '\n'.join(body)))
                body.clear()
                mode = None
            else:
                body.append(line)
            continue
        if mode == 'math':
            raw.append(line)
            if close in stripped:
                head, _, tail = stripped.partition(close)
                close_math(head + (close if keep_close else ''))
                if tail.strip():
                    prose.append(tail)
            else:
                body.append(line)
            continue
        if stripped.startswith('```'):
            flush_prose()
            mode = 'code'
            continue
        opener = _math_opener(stripped)
        if opener is None:
            prose.append(line)
            continue
        flush_prose()
        content, close, keep_close, search_from = opener
        if close in content[search_from:]:
            index = content.index(close, search_from)
            blocks.append(('math', (content[:index] + (close if keep_close else '')).strip()))
            if content[index + len(close):].strip():
                prose.append(content[index + len(close):])
        else:
            mode = 'math'
            raw.append(line)
            body.append(content)
    if mode == 'code':
        blocks.append(('code', '\n'.join(body)))
    elif mode == 'math':
        blocks.append(('code', '\n'.join(raw)))
    flush_prose()
    return blocks
