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


@functools.lru_cache(maxsize=256)
def _render(latex: str, color: str, scale: int, size: int) -> Rendered | None:
    loaded = _mathtext()
    if loaded is None or not latex or '$' in latex:
        return None
    parser, figure, font_properties = loaded
    source = '$' + _DISPLAY_FRAC.sub(r'\\dfrac', latex) + '$'
    prop = font_properties(size=size, math_fontfamily='cm')
    buffer = io.BytesIO()
    try:
        # Like matplotlib.mathtext.math_to_image, but with a transparent background and margin.
        width, height, depth, _, _ = parser.parse(source, dpi=_POINTS_PER_INCH, prop=prop)
        width, height = width + 2 * _PADDING, height + 2 * _PADDING
        fig = figure(figsize=(width / _POINTS_PER_INCH, height / _POINTS_PER_INCH))
        fig.text(_PADDING / width, (depth + _PADDING) / height, source, fontproperties=prop,
                 color=color)
        fig.savefig(buffer, dpi=_SCREEN_DPI * scale, format='png', transparent=True)
    except Exception as error:  # noqa: BLE001 - mathtext fails in many ways on unsupported input
        log.debug('mathtext could not render %r: %s', latex, error)
        return None
    png = buffer.getvalue()
    width, height = struct.unpack('>II', png[16:24])  # PNG IHDR header
    return png, width, height
