"""LaTeX formulas as text: Pango markup with subscripts, superscripts and Unicode
symbols. Used for inline formulas ($…$) and as a fallback for the ones latex_image
cannot render.

- to_markup(): the formula as Pango markup.
- split_lines(): splits multi-line environments (aligned, cases…) into lines.
"""

import re

from gi.repository import GLib

_ENVIRONMENT = re.compile(r'\\begin\{([a-zA-Z]+\*?)\}(?:\{[^}]*\})?(.*?)\\end\{\1\}', re.S)
_LINE_BREAK = re.compile(r'\\\\(?:\[[^\]]*\])?')


def split_lines(latex):
    """The lines of a formula: splits on \\\\ and removes environments and alignment &."""
    match = _ENVIRONMENT.search(latex)
    body = match.group(2) if match else latex
    lines = [line.replace('&', ' ').strip() for line in _LINE_BREAK.split(body)]
    return [line for line in lines if line] or [latex.strip()]



GREEK = {
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ϵ', 'varepsilon': 'ε',
    'zeta': 'ζ', 'eta': 'η', 'theta': 'θ', 'vartheta': 'ϑ', 'iota': 'ι', 'kappa': 'κ',
    'lambda': 'λ', 'mu': 'μ', 'nu': 'ν', 'xi': 'ξ', 'pi': 'π', 'varpi': 'ϖ', 'rho': 'ρ',
    'varrho': 'ϱ', 'sigma': 'σ', 'varsigma': 'ς', 'tau': 'τ', 'upsilon': 'υ', 'phi': 'ϕ',
    'varphi': 'φ', 'chi': 'χ', 'psi': 'ψ', 'omega': 'ω',
    'Gamma': 'Γ', 'Delta': 'Δ', 'Theta': 'Θ', 'Lambda': 'Λ', 'Xi': 'Ξ', 'Pi': 'Π',
    'Sigma': 'Σ', 'Upsilon': 'Υ', 'Phi': 'Φ', 'Psi': 'Ψ', 'Omega': 'Ω',
}
# Relations and operators: surrounded by spaces.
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
    """Parenthesized if it is more than a single term (for fractions and roots)."""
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
                continue  # stray brace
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
        """The text inside {…} verbatim (text mode), unconverted."""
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
        """Optional […] (the index of \\sqrt[n]{x})."""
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
            return symbol  # sign, not an operation: -x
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
        if name in BOLD_COMMANDS or name == 'boxed':  # a frame is not possible: bold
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
                self.take()  # \left. and \right. draw nothing
            return ''
        return GLib.markup_escape_text(name)  # unknown: keep at least the name

    def convert(self):
        markup = self.sequence().replace('</i><i>', '')  # <i>m</i><i>e</i> → <i>me</i>
        markup = re.sub(' {2,}', ' ', markup)
        return re.sub(r'[ \u2009]*\n[ \u2009]*', '\n', markup).strip()


def to_markup(latex, display=False):
    """The formula as Pango markup. display: line breaks (\\\\) are kept."""
    return _Converter(latex, display).convert()
