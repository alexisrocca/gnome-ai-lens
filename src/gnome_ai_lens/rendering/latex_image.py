"""LaTeX formulas as images, using matplotlib's mathtext (no TeX required).

matplotlib is optional: without it, or if the formula uses something mathtext does
not support, render_png() returns None and the caller falls back to
latex_markup.to_markup().
"""

from __future__ import annotations

import functools
import io
import logging
import re
import struct

log = logging.getLogger(__name__)

_DISPLAY_FRAC = re.compile(r'\\frac(?![a-zA-Z])')
_BOXED = re.compile(r'\\boxed(?![a-zA-Z])\s*')
# \boxed{…}, which mathtext does not know: the frame is drawn around that part.
_BOX_PADDING = 3  # points between the frame and what it encloses
_BOX_GAP = 2      # points between the frame and what is next to it
# Transparent margin, in points: mathtext's bounding box is tight and, once converted to
# pixels, glyph edges (the top of a numerator, a root) used to be clipped.
_PADDING = 3
_POINTS_PER_INCH = 72
_SCREEN_DPI = 96

Rendered = tuple[bytes, int, int]  # (png, width, height) in pixels


@functools.cache
def _mathtext():
    """matplotlib's (parser, Figure, FontProperties), or None if it is not installed."""
    try:
        from matplotlib.figure import Figure
        from matplotlib.font_manager import FontProperties
        from matplotlib.mathtext import MathTextParser
    except ImportError:
        log.info('matplotlib not available: formulas are shown as text')
        return None
    return MathTextParser('path'), Figure, FontProperties


def renderer_available() -> bool:
    return _mathtext() is not None


def render_png(latex: str, color: str = '#000000', scale: int = 1, size: int = 14) -> Rendered | None:
    """One line of LaTeX as a transparent PNG in the given color, or None if impossible.

    Rendered in display style (\\frac as \\dfrac) with the LaTeX typeface
    (Computer Modern), at `scale` pixels per logical pixel. Results are cached.
    """
    return _render(latex.strip(), color, scale, size)


def boxed_parts(latex: str) -> list[tuple[str, bool]]:
    """The formula split into (latex, boxed) parts at each top-level \\boxed{…}. A
    \\boxed inside a group (a fraction, a root) is dropped: mathtext cannot frame it."""
    parts, position = [], 0
    for match in _BOXED.finditer(latex):
        start, end = match.start(), match.end()
        depth = latex[:start].count('{') - latex[:start].count('}')
        if depth or end >= len(latex) or latex[end] != '{':
            continue
        level, close = 0, None
        for index in range(end, len(latex)):
            level += {'{': 1, '}': -1}.get(latex[index], 0)
            if level == 0:
                close = index
                break
        if close is None:
            continue
        parts += [(latex[position:start], False), (latex[end + 1:close], True)]
        position = close + 1
    parts.append((latex[position:], False))
    return [(_BOXED.sub('', text).strip(), boxed) for text, boxed in parts
            if text.strip()]


@functools.lru_cache(maxsize=256)
def _render(latex: str, color: str, scale: int, size: int) -> Rendered | None:
    loaded = _mathtext()
    if loaded is None or not latex or '$' in latex:
        return None
    parser, figure, font_properties = loaded
    prop = font_properties(size=size, math_fontfamily='cm')
    buffer = io.BytesIO()
    try:
        # Like matplotlib.mathtext.math_to_image, but with a transparent background and
        # margin, and each part placed on a common baseline (with a frame if boxed).
        placed, x, ascent, descent = [], _PADDING, 0, 0
        for text, boxed in boxed_parts(latex):
            source = '$' + _DISPLAY_FRAC.sub(r'\\dfrac', text) + '$'
            width, height, depth, _, _ = parser.parse(source, dpi=_POINTS_PER_INCH, prop=prop)
            pad = _BOX_PADDING if boxed else 0
            if placed:
                x += _BOX_GAP if boxed or placed[-1][4] else 0
            placed.append((source, x + pad, width, (height - depth, depth), boxed))
            x += width + 2 * pad
            ascent = max(ascent, height - depth + pad)
            descent = max(descent, depth + pad)
        if not placed:
            return None
        width, height = x + _PADDING, ascent + descent + 2 * _PADDING
        fig = figure(figsize=(width / _POINTS_PER_INCH, height / _POINTS_PER_INCH))
        baseline = descent + _PADDING
        for source, left, part_width, (part_ascent, part_depth), boxed in placed:
            fig.text(left / width, baseline / height, source, fontproperties=prop, color=color)
            if boxed:
                from matplotlib.patches import Rectangle
                bottom = baseline - part_depth - _BOX_PADDING
                fig.add_artist(Rectangle(
                    ((left - _BOX_PADDING) / width, bottom / height),
                    (part_width + 2 * _BOX_PADDING) / width,
                    (part_ascent + part_depth + 2 * _BOX_PADDING) / height,
                    transform=fig.transFigure, fill=False, edgecolor=color, linewidth=0.8))
        fig.savefig(buffer, dpi=_SCREEN_DPI * scale, format='png', transparent=True)
    except Exception as error:  # noqa: BLE001 - mathtext fails in many ways on unsupported input
        log.debug('mathtext could not render %r: %s', latex, error)
        return None
    png = buffer.getvalue()
    width, height = struct.unpack('>II', png[16:24])  # PNG IHDR header
    return png, width, height
