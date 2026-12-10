"""Charts the agent describes as data (a ```chart block with JSON), drawn with matplotlib.

The agent never needs to run code or write files to show a chart: it sends

    {"type": "bar", "title": "Ventas por mes", "x": ["ene", "feb"],
     "series": [{"name": "2025", "values": [3, 5]}], "xlabel": "", "ylabel": "millones"}

type: bar, barh, line, area, scatter or pie. A single series may be given as
"values" instead of "series", and "labels" as an alias of "x".

Colors follow a validated colorblind-safe categorical order, stepped separately for
light and dark backgrounds; text uses the window's text color, never a series color.
"""

from __future__ import annotations

import functools
import io
import json
import logging
import math
import struct
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

TYPES = ('bar', 'barh', 'line', 'area', 'scatter', 'pie')
MAX_SERIES = 8   # never more hues than the palette has
MAX_SLICES = 6   # a pie with more slices folds the rest into "Otros"
MAX_POINTS = 2000

# Categorical palette (fixed order, never cycled): light and dark steps.
PALETTE_LIGHT = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']
PALETTE_DARK = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263']

WIDTH, HEIGHT = 560, 320  # logical pixels; the widget shrinks it in narrow windows
_SCREEN_DPI = 96

Rendered = tuple[bytes, int, int]  # (png, width, height) in pixels


@dataclass(frozen=True)
class Series:
    name: str
    values: tuple[float | None, ...]


@dataclass(frozen=True)
class Chart:
    type: str
    x: tuple[str, ...]
    series: tuple[Series, ...]
    title: str = ''
    xlabel: str = ''
    ylabel: str = ''
    notes: tuple[str, ...] = field(default=())  # what was adjusted to draw it


def _number(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'«{value}» no es un número')
    return None if math.isnan(value) else float(value)


def parse_chart(text: str) -> Chart:
    """The chart described by a ```chart block. ValueError (in Spanish) if it is not valid."""
    try:
        spec = json.loads(text)
    except ValueError as error:
        raise ValueError(f'el JSON no es válido ({error})') from None
    if not isinstance(spec, dict):
        raise ValueError('se esperaba un objeto JSON')
    kind = str(spec.get('type', 'bar')).lower()
    if kind not in TYPES:
        raise ValueError(f'tipo «{kind}» desconocido (se admiten: {", ".join(TYPES)})')
    raw_series = spec.get('series')
    if raw_series is None and 'values' in spec:
        raw_series = [{'name': spec.get('name', ''), 'values': spec['values']}]
    if not isinstance(raw_series, list) or not raw_series:
        raise ValueError('faltan los datos: "series" (o "values")')
    notes = []
    if len(raw_series) > MAX_SERIES:
        notes.append(f'se muestran las primeras {MAX_SERIES} series de {len(raw_series)}')
        raw_series = raw_series[:MAX_SERIES]
    series = []
    for index, item in enumerate(raw_series):
        if not isinstance(item, dict) or not isinstance(item.get('values'), list):
            raise ValueError(f'la serie {index + 1} no tiene "values"')
        values = tuple(_number(v) for v in item['values'][:MAX_POINTS])
        series.append(Series(str(item.get('name') or ''), values))
    length = max(len(s.values) for s in series)
    x = spec.get('x', spec.get('labels'))
    if x is None:
        x = list(range(1, length + 1))
    if not isinstance(x, list):
        raise ValueError('"x" tiene que ser una lista')
    x = tuple(str(v) for v in x[:MAX_POINTS])
    if len(x) < length:
        x += tuple(str(i + 1) for i in range(len(x), length))
    if kind == 'pie':
        series, x, pie_notes = _pie_data(series[0], x)
        notes += pie_notes
    return Chart(kind, x, tuple(series), str(spec.get('title') or ''),
                 str(spec.get('xlabel') or ''), str(spec.get('ylabel') or ''), tuple(notes))


def _pie_data(single: Series, x):
    pairs = [(label, value) for label, value in zip(x, single.values, strict=False) if value]
    if any(value < 0 for _, value in pairs):
        raise ValueError('un gráfico de torta no admite valores negativos')
    notes = []
    if len(pairs) > MAX_SLICES:
        pairs.sort(key=lambda pair: pair[1], reverse=True)
        rest = pairs[MAX_SLICES - 1:]
        pairs = pairs[:MAX_SLICES - 1] + [('Otros', sum(value for _, value in rest))]
        notes.append(f'{len(rest)} porciones pequeñas se agruparon en «Otros»')
    return [Series(single.name, tuple(v for _, v in pairs))], tuple(label for label, _ in pairs), notes


def data_table(chart: Chart) -> str:
    """The chart's data as aligned text (its table view)."""
    names = [s.name or (f'Serie {i + 1}' if len(chart.series) > 1 else 'Valor')
             for i, s in enumerate(chart.series)]
    rows = [[chart.xlabel or '', *names]]
    for index, label in enumerate(chart.x):
        cells = []
        for s in chart.series:
            value = s.values[index] if index < len(s.values) else None
            cells.append('—' if value is None else f'{value:g}')
        rows.append([label, *cells])
    widths = [max(len(row[col]) for row in rows) for col in range(len(rows[0]))]
    return '\n'.join('  '.join(cell.ljust(widths[0]) if col == 0 else cell.rjust(widths[col])
                               for col, cell in enumerate(row)).rstrip() for row in rows)


@functools.cache
def _matplotlib():
    try:
        from matplotlib.figure import Figure
    except ImportError:
        log.info('matplotlib not available: charts are shown as data')
        return None
    return Figure


def renderer_available() -> bool:
    return _matplotlib() is not None


def render_chart(chart: Chart, text_color: str, dark: bool, scale: int = 1) -> Rendered | None:
    """The chart as a transparent PNG at `scale` pixels per logical pixel, or None."""
    return _render(chart, text_color, dark, scale)


@functools.lru_cache(maxsize=64)
def _render(chart: Chart, text_color: str, dark: bool, scale: int) -> Rendered | None:
    figure = _matplotlib()
    if figure is None:
        return None
    palette = PALETTE_DARK if dark else PALETTE_LIGHT
    fig = figure(figsize=(WIDTH / _SCREEN_DPI, HEIGHT / _SCREEN_DPI), dpi=_SCREEN_DPI)
    try:
        _draw(fig, chart, palette, text_color)
        buffer = io.BytesIO()
        fig.savefig(buffer, dpi=_SCREEN_DPI * scale, format='png', transparent=True)
    except Exception as error:  # noqa: BLE001 - matplotlib fails in many ways on odd data
        log.warning('could not draw the chart: %s', error)
        return None
    png = buffer.getvalue()
    width, height = struct.unpack('>II', png[16:24])
    return png, width, height


def _draw(fig, chart: Chart, palette, ink):
    fig.patch.set_alpha(0)
    font = {'family': 'sans-serif', 'size': 9}
    secondary = (*_rgb(ink), 0.7)
    hairline = (*_rgb(ink), 0.12)
    ax = fig.add_subplot()
    ax.set_facecolor('none')
    if chart.title:
        fig.suptitle(chart.title, x=0.02, ha='left', fontsize=11, fontweight='bold', color=ink,
                     fontfamily='sans-serif')

    if chart.type == 'pie':
        values = chart.series[0].values
        wedges, *_ = ax.pie(values, colors=palette[:len(values)], startangle=90, counterclock=False,
                            wedgeprops={'width': 0.42, 'linewidth': 2, 'edgecolor': (0, 0, 0, 0)})
        total = sum(values)
        shares = [f'{label}  {value / total:.0%}' for label, value in zip(chart.x, values, strict=True)]
        ax.legend(wedges, shares,
                  loc='center left', bbox_to_anchor=(1, 0.5), frameon=False, labelcolor=ink,
                  prop=font)
        ax.set_aspect('equal')
        fig.tight_layout()
        return

    positions = list(range(len(chart.x)))
    count = len(chart.series)
    horizontal = chart.type == 'barh'
    band = 0.8
    # Thin bars: at most ~24 px thick (the plot spans about 85 % of the width, or 70 %
    # of the height for horizontal bars), the rest of each band stays as air.
    plot_pixels = HEIGHT * 0.7 if horizontal else WIDTH * 0.85
    bar = min(band / count, 26 * max(len(positions), 1) / plot_pixels)
    for index, series in enumerate(chart.series):
        color = palette[index]
        values = [v if v is not None else math.nan for v in series.values]
        xs = positions[:len(values)]
        label = series.name or None
        if chart.type in ('bar', 'barh'):
            offset = (index - (count - 1) / 2) * bar
            spots = [p + offset for p in xs]
            plain = [0 if math.isnan(v) else v for v in values]
            if horizontal:
                ax.barh(spots, plain, height=bar * 0.9, color=color, label=label)
            else:
                ax.bar(spots, plain, width=bar * 0.9, color=color, label=label)
        elif chart.type == 'scatter':
            ax.scatter(xs, values, s=36, color=color, label=label, edgecolors='none', zorder=3)
        else:
            ax.plot(xs, values, color=color, linewidth=2, solid_capstyle='round',
                    solid_joinstyle='round', label=label, zorder=3)
            if chart.type == 'area':
                ax.fill_between(xs, values, color=color, alpha=0.18, linewidth=0)

    category_axis, value_axis = (ax.yaxis, ax.xaxis) if horizontal else (ax.xaxis, ax.yaxis)
    category_axis.set_ticks(positions, labels=chart.x)
    if horizontal:
        ax.invert_yaxis()  # the first category on top, as it was written
    if len(chart.x) > 8 and not horizontal:
        step = math.ceil(len(chart.x) / 8)
        for index, tick in enumerate(ax.get_xticklabels()):
            tick.set_visible(index % step == 0)
    ax.grid(axis='x' if horizontal else 'y', color=hairline, linewidth=1, linestyle='-')
    ax.set_axisbelow(True)
    for side, spine in ax.spines.items():
        spine.set_visible(side == ('left' if horizontal else 'bottom'))
        spine.set_color(hairline)
    ax.tick_params(colors=secondary, labelcolor=secondary, length=0, labelsize=9)
    value_axis.set_major_formatter(_value_formatter())
    if chart.xlabel:
        ax.set_xlabel(chart.xlabel, color=secondary, fontsize=9)
    if chart.ylabel:
        ax.set_ylabel(chart.ylabel, color=secondary, fontsize=9)
    if count > 1:
        ax.legend(loc='upper left', bbox_to_anchor=(0, 1.0), ncols=min(count, 4), frameon=False,
                  labelcolor=ink, prop=font, handlelength=1.2, borderaxespad=0)
        ax.margins(y=0.18)
    fig.tight_layout()


def _value_formatter():
    from matplotlib.ticker import FuncFormatter

    def short(value, _position):
        for size, suffix in ((1e9, ' mil M'), (1e6, ' M'), (1e3, ' k')):
            if abs(value) >= size:
                return f'{value / size:g}{suffix}'.replace('.', ',')
        return f'{value:g}'.replace('.', ',')
    return FuncFormatter(short)


def _rgb(color):
    color = color.lstrip('#')
    return tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))
