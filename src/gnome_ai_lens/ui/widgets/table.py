"""A Markdown table: aligned columns that scroll sideways when they do not fit."""

from gi.repository import Gtk

from ...rendering.markdown import inline_markup, parse_table
from .common import copy_button, set_markup

ALIGN = {'left': 0.0, 'center': 0.5, 'right': 1.0}


class TableBlock(Gtk.Box):
    def __init__(self, text):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START,
                         css_classes=['md-table'])
        self.source = text
        header, aligns, rows = parse_table(text)
        self.columns, self.rows = len(header), len(rows)
        grid = Gtk.Grid(css_classes=['md-table-grid'])
        for row_index, row in enumerate([header, *rows]):
            for column, cell in enumerate(row):
                # No wrapping: a wide table scrolls sideways (wrapped cells inside a
                # scroller are measured at their narrowest and grow very tall).
                label = Gtk.Label(xalign=ALIGN[aligns[column]], selectable=True, focusable=False,
                                  css_classes=['md-cell'])
                set_markup(label, inline_markup(cell))
                if row_index == 0:
                    label.add_css_class('md-head')
                elif row_index % 2 == 0:
                    label.add_css_class('md-even')
                grid.attach(label, column, row_index, 1, 1)
        header = Gtk.Box(css_classes=['code-header', 'table-header'])
        header.append(Gtk.Image(icon_name='view-grid-symbolic', css_classes=['dim-label']))
        header.append(Gtk.Label(label='Tabla', xalign=0, hexpand=True, margin_start=6,
                                css_classes=['caption', 'code-language']))
        header.append(copy_button(text, 'Copiar la tabla en Markdown'))
        self.append(header)
        self.append(Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                       propagate_natural_height=True,
                                       propagate_natural_width=True, child=grid))
