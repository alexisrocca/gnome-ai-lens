"""Simple Markdown → Pango markup (what Gtk.Label understands).

Not a full parser: it covers what Claude uses in short replies (bold, italics,
`code`, links, headings, lists, quotes, ``` blocks) and LaTeX formulas: display
formulas ($$…$$, \\[…\\], \\begin{…}) are rendered separately; inline formulas
($…$, \\(…\\)) are converted to text with subscripts and symbols.
"""

import re

from gi.repository import GLib

from .latex_markup import to_markup as latex_markup

_INLINE_CODE = re.compile(r'`([^`\n]+)`')
# $$…$$ and \(…\) within a line, or $…$ following Pandoc's rule: the opening $ is
# attached to the content and the closing one is not followed by a digit ("$5 and $10").
_INLINE_MATH = re.compile(r'\$\$(.+?)\$\$|\\\((.+?)\\\)'
                          r'|(?<![\\$\w])\$(?=[^\s$])(.+?)(?<=[^\s\\$])\$(?![\d$\w])')
_BOLD = re.compile(r'\*\*(.+?)\*\*')
_ITALIC = re.compile(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])')
_LINK = re.compile(r'\[([^\]\n]+)\]\(([^)\s]+)\)')
_HEADING = re.compile(r'^(#{1,6})\s+(.*)$')
_BULLET = re.compile(r'^(\s*)[-*+]\s+(.*)$')
_RULE = re.compile(r'\s*([-*_])\1{2,}\s*')
# An image alone on its line: ![description](source "optional title")
# Between paragraphs, a blank line at half the size: a full one leaves too much room.
PARAGRAPH_GAP = '<span size="50%"> </span>'
_IMAGE = re.compile(r'^\s*!\[([^\]\n]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)\s*$')
_TABLE_RULE = re.compile(r'\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?')
_TABLE = re.compile(r'((?:^\|.*\|\s*$\n?)+)', re.M)
_MATH_ENV = re.compile(r'\\begin\{(equation|align|aligned|gather|gathered|multline|split|'
                       r'cases|eqnarray|[pbBvV]?matrix)\*?\}')
# Private-use markers (GLib truncates strings at NUL).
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
        if not line.strip():
            if lines and lines[-1] != PARAGRAPH_GAP:
                lines.append(PARAGRAPH_GAP)
            continue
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
    """If the line opens a display formula: (content, closing delimiter, whether the
    delimiter belongs to the formula, where to search for it from). Otherwise None."""
    if stripped.startswith('$$'):
        return stripped[2:], '$$', False, 0
    if stripped.startswith('\\['):
        return stripped[2:], '\\]', False, 0
    match = _MATH_ENV.match(stripped)
    if match:  # \begin{aligned}…\end{aligned}: environments stay in the formula
        return stripped, '\\end{' + match.group(0)[len('\\begin{'):], True, match.end()
    return None


class Code(str):
    """The text of a code block; `language` is what followed the opening ``` (or '').
    It compares as its text, so blocks can be compared while a reply arrives."""

    language = ''

    def __new__(cls, text, language=''):
        code = super().__new__(cls, text)
        code.language = language
        return code


def parse_table(text):
    """(header, alignments, rows) of a Markdown table; alignments are 'left', 'center'
    or 'right'. Rows are padded to the header's width."""
    def cells(line):
        line = line.strip()
        if line.startswith('|'):
            line = line[1:]
        if line.endswith('|') and not line.endswith('\\|'):
            line = line[:-1]
        return [cell.strip().replace('\\|', '|') for cell in re.split(r'(?<!\\)\|', line)]

    lines = [line for line in text.strip().split('\n') if line.strip()]
    header = cells(lines[0]) if lines else []
    aligns = ['left'] * len(header)
    body = lines[1:]
    if body and _TABLE_RULE.fullmatch(body[0].strip()):
        for index, cell in enumerate(cells(body[0])[:len(header)]):
            if cell.startswith(':') and cell.endswith(':'):
                aligns[index] = 'center'
            elif cell.endswith(':'):
                aligns[index] = 'right'
        body = body[1:]
    rows = []
    for line in body:
        row = cells(line)[:len(header)]
        rows.append(row + [''] * (len(header) - len(row)))
    return header, aligns, rows


def markdown_blocks(text):
    """[(kind, content)] with kind 'text', 'code' (content: Code), 'table', 'math',
    'chart', 'chart-pending' or 'image' (content: (description, source)).

    ```chart blocks are charts (their JSON). An unclosed ``` block or formula (the reply
    is still arriving) is shown as code, and an unclosed chart as 'chart-pending'.
    """
    blocks, prose, body, raw = [], [], [], []
    mode = close = None  # mode: 'code' | 'math'
    language = ''
    keep_close = False

    def flush_prose():
        joined = '\n'.join(prose).strip('\n')
        for chunk in _TABLE.split(joined) if joined else []:
            if chunk.strip():
                kind = 'table' if chunk.lstrip().startswith('|') else 'text'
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
                text = '\n'.join(body)
                blocks.append(('chart', text) if language == 'chart' else ('code', Code(text, language)))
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
            language = stripped[3:].strip().lower()
            continue
        image = _IMAGE.match(line)
        if image:
            flush_prose()
            blocks.append(('image', (image.group(1).strip(), image.group(2))))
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
        blocks.append(('chart-pending', '') if language == 'chart'
                      else ('code', Code('\n'.join(body), language)))
    elif mode == 'math':
        blocks.append(('code', '\n'.join(raw)))
    flush_prose()
    return blocks
