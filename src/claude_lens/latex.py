"""Fórmulas LaTeX.

- render_png(): dibuja una fórmula con el mathtext de matplotlib (no hace falta
  TeX instalado). Si matplotlib no está o la fórmula usa algo que mathtext no
  soporta, devuelve None.
- to_markup(): la fórmula como markup de Pango (subíndices, superíndices y
  símbolos Unicode), para las fórmulas dentro del texto y como plan B.
- split_lines(): separa entornos de varias líneas (aligned, cases…) en líneas.
"""

import io
import logging
import re
import struct
from collections import OrderedDict

from gi.repository import GLib

log = logging.getLogger(__name__)

# --------------------------------------------------------------------- dibujo

_DISPLAY_FRAC = re.compile(r'\\frac(?![a-zA-Z])')
_cache = OrderedDict()   # (latex, color, escala, tamaño) -> (png, ancho, alto) | None
_CACHE_SIZE = 256
# Margen transparente, en puntos: la caja que calcula mathtext es justa y, al pasar a
# píxeles, los bordes de los glifos (el tope de un numerador, una raíz) quedaban cortados.
_PADDING = 3
_mathtext = False         # False: todavía no se intentó importar; None: no está


def _load_mathtext():
    global _mathtext
    if _mathtext is False:
        try:
            from matplotlib.figure import Figure
            from matplotlib.font_manager import FontProperties
            from matplotlib.mathtext import MathTextParser
            _mathtext = (MathTextParser('path'), Figure, FontProperties)
        except ImportError:
            log.info('sin matplotlib: las fórmulas se muestran como texto')
            _mathtext = None
    return _mathtext


def renderer_available():
    return _load_mathtext() is not None


def render_png(latex, color='#000000', scale=1, size=14):
    """(png, ancho, alto) en píxeles de pantalla de una línea de LaTeX, o None.

    Se dibuja en estilo display (\\frac como \\dfrac) con la tipografía de LaTeX.
    """
    latex = latex.strip()
    key = (latex, color, scale, size)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    loaded = _load_mathtext()
    if loaded is None or not latex or '$' in latex:
        return None
    parser, figure, font_properties = loaded
    display = _DISPLAY_FRAC.sub(r'\\dfrac', latex)
    source = f'${display}$'
    prop = font_properties(size=size, math_fontfamily='cm')  # la tipografía de LaTeX
    buffer = io.BytesIO()
    try:
        # Como matplotlib.mathtext.math_to_image, pero con fondo transparente.
        width, height, depth, _, _ = parser.parse(source, dpi=72, prop=prop)
        width, height = width + 2 * _PADDING, height + 2 * _PADDING
        fig = figure(figsize=(width / 72, height / 72))
        fig.text(_PADDING / width, (depth + _PADDING) / height, source, fontproperties=prop,
                 color=color)
        fig.savefig(buffer, dpi=96 * scale, format='png', transparent=True)
    except Exception as error:  # noqa: BLE001 - mathtext falla de muchas formas con LaTeX que no soporta
        log.debug('mathtext no pudo con %r: %s', latex, error)
        result = None
    else:
        png = buffer.getvalue()
        width, height = struct.unpack('>II', png[16:24])  # cabecera IHDR del PNG
        result = (png, width, height)
    _cache[key] = result
    if len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return result


_ENVIRONMENT = re.compile(r'\\begin\{([a-zA-Z]+\*?)\}(?:\{[^}]*\})?(.*?)\\end\{\1\}', re.S)
_LINE_BREAK = re.compile(r'\\\\(?:\[[^\]]*\])?')


def split_lines(latex):
    """Las líneas de una fórmula: separa \\\\ y saca los entornos y los & de alineación."""
    match = _ENVIRONMENT.search(latex)
    body = match.group(2) if match else latex
    lines = [line.replace('&', ' ').strip() for line in _LINE_BREAK.split(body)]
    return [line for line in lines if line] or [latex.strip()]


# ------------------------------------------------------------- como texto

GREEK = {
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ϵ', 'varepsilon': 'ε',
    'zeta': 'ζ', 'eta': 'η', 'theta': 'θ', 'vartheta': 'ϑ', 'iota': 'ι', 'kappa': 'κ',
    'lambda': 'λ', 'mu': 'μ', 'nu': 'ν', 'xi': 'ξ', 'pi': 'π', 'varpi': 'ϖ', 'rho': 'ρ',
    'varrho': 'ϱ', 'sigma': 'σ', 'varsigma': 'ς', 'tau': 'τ', 'upsilon': 'υ', 'phi': 'ϕ',
    'varphi': 'φ', 'chi': 'χ', 'psi': 'ψ', 'omega': 'ω',
    'Gamma': 'Γ', 'Delta': 'Δ', 'Theta': 'Θ', 'Lambda': 'Λ', 'Xi': 'Ξ', 'Pi': 'Π',
    'Sigma': 'Σ', 'Upsilon': 'Υ', 'Phi': 'Φ', 'Psi': 'Ψ', 'Omega': 'Ω',
}
# Relaciones y operaciones: van con espacio a los lados.
OPERATORS = {
    'cdot': '·', 'times': '×', 'div': '÷', 'pm': '±', 'mp': '∓', 'ast': '∗',
    'leq': '≤', 'le': '≤', 'geq': '≥', 'ge': '≥', 'neq': '≠', 'ne': '≠', 'approx': '≈',
    'equiv': '≡', 'sim': '∼', 'simeq': '≃', 'cong': '≅', 'propto': '∝', 'll': '≪', 'gg': '≫',
    'to': '→', 'rightarrow': '→', 'leftarrow': '←', 'Rightarrow': '⇒', 'Leftarrow': '⇐',
    'implies': '⇒', 'iff': '⇔', 'Leftrightarrow': '⇔', 'leftrightarrow': '↔', 'mapsto': '↦',
    'in': '∈', 'notin': '∉', 'subset': '⊂', 'subseteq': '⊆', 'supset': '⊃', 'supseteq': '⊇',
    'cup': '∪', 'cap': '∩', 'land': '∧', 'wedge': '∧', 'lor': '∨', 'vee': '∨', 'oplus': '⊕',
    'otimes': '⊗', 'circ': '∘', 'perp': '⊥', 'parallel': '∥', 'mid': '∣',
}
SYMBOLS = {
    'infty': '∞', 'sum': '∑', 'prod': '∏', 'int': '∫', 'iint': '∬', 'oint': '∮',
    'partial': '∂', 'nabla': '∇', 'forall': '∀', 'exists': '∃', 'emptyset': '∅', 'varnothing': '∅',
    'ldots': '…', 'dots': '…', 'cdots': '⋯', 'vdots': '⋮', 'ddots': '⋱', 'degree': '°',
    'angle': '∠', 'neg': '¬', 'langle': '⟨', 'rangle': '⟩', 'lfloor': '⌊', 'rfloor': '⌋',
    'lceil': '⌈', 'rceil': '⌉', 'hbar': 'ħ', 'ell': 'ℓ', 'Re': 'ℜ', 'Im': 'ℑ', 'aleph': 'ℵ',
    'prime': '′', 'star': '⋆', 'bullet': '•', 'checkmark': '✓', 'quad': '\u2003',
    'qquad': '\u2003\u2003', 'lbrace': '{', 'rbrace': '}', 'vert': '|', 'Vert': '‖',
}
FUNCTIONS = {'sin', 'cos', 'tan', 'cot', 'sec', 'csc', 'arcsin', 'arccos', 'arctan', 'sinh',
             'cosh', 'tanh', 'log', 'ln', 'lg', 'exp', 'lim', 'max', 'min', 'sup', 'inf', 'det',
             'dim', 'ker', 'gcd', 'deg', 'arg', 'mod'}
ACCENTS = {'vec': '\u20d7', 'hat': '\u0302', 'widehat': '\u0302', 'bar': '\u0305',
           'overline': '\u0305', 'dot': '\u0307', 'ddot': '\u0308', 'tilde': '\u0303',
           'widetilde': '\u0303'}
TEXT_COMMANDS = {'text', 'textrm', 'textit', 'textsf', 'mbox', 'mathrm', 'operatorname',
                 'mathsf', 'mathit', 'mathcal', 'mathscr', 'mathfrak'}
BOLD_COMMANDS = {'mathbf', 'textbf', 'boldsymbol', 'bm'}
DOUBLE_STRUCK = {'R': 'ℝ', 'N': 'ℕ', 'Z': 'ℤ', 'Q': 'ℚ', 'C': 'ℂ', 'P': 'ℙ', 'E': '𝔼'}
FRACTIONS = {'frac', 'dfrac', 'tfrac', 'cfrac'}
IGNORED = {'displaystyle', 'textstyle', 'scriptstyle', 'limits', 'nolimits', 'left', 'right',
           'big', 'Big', 'bigg', 'Bigg', 'bigl', 'bigr', 'Bigl', 'Bigr', 'middle', 'label',
           'nonumber', 'notag', 'tag'}
ESCAPED = {'{': '{', '}': '}', ',': '\u2009', ';': ' ', ':': ' ', '>': ' ', '!': '', ' ': ' ',
           '%': '%', '_': '_', '$': '$', '#': '#', '&': '&amp;', '|': '‖'}

_TOKEN = re.compile(r'\\([a-zA-Z]+)\*?|\\(.)|([{}])|(\s+)|(.)', re.S)
_TAG = re.compile(r'<[^>]+>')


def _plain(markup):
    return _TAG.sub('', markup)


def _wrap(markup):
    """Entre paréntesis si es más que un solo término (para fracciones y raíces)."""
    plain = _plain(markup).strip()
    if len(plain) > 1 and re.search(r'[\s+−=·×±/]', plain) and not (
            plain.startswith('(') and plain.endswith(')')):
        return f'({markup.strip()})'
    return markup.strip()


class _Converter:
    def __init__(self, latex, display):
        self.display = display
        self.tokens = []
        for match in _TOKEN.finditer(latex):
            command, escaped, brace, space, char = match.groups()
            if command:
                self.tokens.append(('cmd', command))
            elif escaped is not None:
                self.tokens.append(('esc', escaped))
            elif brace:
                self.tokens.append(('open' if brace == '{' else 'close', brace))
            elif space:
                self.tokens.append(('space', ' '))
            else:
                self.tokens.append(('char', char))
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self):
        token = self.peek()
        self.pos += 1
        return token

    def sequence(self, in_group=False):
        out = []
        while (token := self.peek()) is not None:
            if token[0] == 'close':
                self.take()
                if in_group:
                    break
                continue  # llave suelta
            out.append(self.atom(out))
        return ''.join(out)

    def argument(self):
        while (token := self.peek()) is not None and token[0] == 'space':
            self.take()
        if token is None:
            return ''
        if token[0] == 'open':
            self.take()
            return self.sequence(in_group=True)
        return self.atom([])

    def raw_argument(self):
        """El texto de {…} tal cual (modo texto), sin convertir."""
        while (token := self.peek()) is not None and token[0] == 'space':
            self.take()
        if token is None or token[0] != 'open':
            return self.atom([])
        self.take()
        depth, parts = 1, []
        while (token := self.take()) is not None:
            if token[0] == 'open':
                depth += 1
            elif token[0] == 'close':
                depth -= 1
                if depth == 0:
                    break
            parts.append(token[1])
        return GLib.markup_escape_text(''.join(parts))

    def optional(self):
        """[…] opcional (el índice de \\sqrt[n]{x})."""
        token = self.peek()
        if token != ('char', '['):
            return None
        self.take()
        parts = []
        while (token := self.take()) is not None and token != ('char', ']'):
            parts.append('\\' + token[1] if token[0] == 'cmd' else token[1])
        return _Converter(''.join(parts), self.display).convert()

    @staticmethod
    def operator(symbol, out):
        previous = _plain(''.join(out)).rstrip()
        if not previous or previous[-1] in '(=+−·×±≤≥≠≈→⇒/[{,':
            return symbol  # signo, no operación: -x
        return f' {symbol} '

    def atom(self, out):
        kind, value = self.take()
        if kind == 'space':
            return ''
        if kind == 'open':
            return self.sequence(in_group=True)
        if kind == 'char':
            if value == '^':
                return f'<sup>{self.argument()}</sup>'
            if value == '_':
                return f'<sub>{self.argument()}</sub>'
            if value in '+-=<>':
                symbol = {'-': '−', '<': '&lt;', '>': '&gt;'}.get(value, value)
                return self.operator(symbol, out)
            if value == "'":
                return '′'
            if value in '&~':
                return ' '
            if value.isalpha():
                return f'<i>{value}</i>'
            return GLib.markup_escape_text(value)
        if kind == 'esc':
            if value == '\\':
                return '\n' if self.display else ' '
            return ESCAPED.get(value, GLib.markup_escape_text(value))
        return self.command(value, out)

    def command(self, name, out):
        if name in FRACTIONS:
            numerator, denominator = self.argument(), self.argument()
            return f'{_wrap(numerator)}/{_wrap(denominator)}'
        if name == 'sqrt':
            index = self.optional()
            radicand = self.argument()
            return (f'<sup>{index}</sup>' if index else '') + '√' + _wrap(radicand)
        if name in GREEK:
            return GREEK[name]
        if name in OPERATORS:
            return self.operator(OPERATORS[name], out)
        if name in SYMBOLS:
            return SYMBOLS[name]
        if name in FUNCTIONS:
            return name + '\u2009'
        if name in ACCENTS:
            return self.argument() + ACCENTS[name]
        if name in TEXT_COMMANDS:
            return self.raw_argument()
        if name in BOLD_COMMANDS:
            return f'<b>{self.argument()}</b>'
        if name == 'mathbb':
            letters = _plain(self.argument())
            return ''.join(DOUBLE_STRUCK.get(c, c) for c in letters)
        if name == 'not':
            return self.argument() + '\u0338'
        if name in ('begin', 'end'):
            self.raw_argument()
            return '\n' if self.display and name == 'end' else ''
        if name in IGNORED:
            if self.peek() == ('char', '.'):
                self.take()  # \left. y \right. no dibujan nada
            return ''
        return GLib.markup_escape_text(name)  # desconocido: al menos el nombre

    def convert(self):
        markup = self.sequence().replace('</i><i>', '')  # <i>m</i><i>e</i> → <i>me</i>
        markup = re.sub(' {2,}', ' ', markup)
        return re.sub(r'[ \u2009]*\n[ \u2009]*', '\n', markup).strip()


def to_markup(latex, display=False):
    """La fórmula como markup de Pango. display: los saltos de línea (\\\\) se respetan."""
    return _Converter(latex, display).convert()
