"""Charts described as JSON in a reply."""

import unittest

from gnome_ai_lens.rendering.chart import (
    MAX_SERIES,
    PALETTE_DARK,
    PALETTE_LIGHT,
    data_table,
    parse_chart,
    render_chart,
    renderer_available,
)

SALES = ('{"type": "bar", "title": "Ventas", "x": ["ene", "feb"], "series": '
         '[{"name": "2025", "values": [3, 5]}, {"name": "2026", "values": [4, null]}]}')


class ParseChartTest(unittest.TestCase):
    def test_series_and_labels(self):
        chart = parse_chart(SALES)
        self.assertEqual((chart.type, chart.title, chart.x), ('bar', 'Ventas', ('ene', 'feb')))
        self.assertEqual([s.values for s in chart.series], [(3.0, 5.0), (4.0, None)])

    def test_single_series_shortcut(self):
        chart = parse_chart('{"type": "line", "values": [1, 2, 3]}')
        self.assertEqual(chart.x, ('1', '2', '3'))
        self.assertEqual(len(chart.series), 1)

    def test_errors_explain_what_is_wrong(self):
        for text, fragment in [('{nope', 'JSON'), ('{"type": "radar", "values": [1]}', 'radar'),
                               ('{"type": "bar"}', 'faltan'),
                               ('{"values": [1, "dos"]}', 'no es un número')]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, fragment):
                parse_chart(text)

    def test_series_are_capped_to_the_palette(self):
        series = ', '.join(f'{{"values": [{i}]}}' for i in range(MAX_SERIES + 3))
        chart = parse_chart(f'{{"series": [{series}]}}')
        self.assertEqual(len(chart.series), MAX_SERIES)
        self.assertTrue(chart.notes)
        self.assertEqual(len(PALETTE_LIGHT), len(PALETTE_DARK))
        self.assertGreaterEqual(len(PALETTE_LIGHT), MAX_SERIES)

    def test_small_pie_slices_fold_into_others(self):
        chart = parse_chart('{"type": "pie", "labels": ["a","b","c","d","e","f","g","h"], '
                            '"values": [50, 20, 10, 8, 5, 4, 2, 1]}')
        self.assertEqual(chart.x[-1], 'Otros')
        self.assertEqual(chart.series[0].values[-1], 7)  # 4 + 2 + 1
        self.assertEqual(len(chart.x), 6)

    def test_data_table(self):
        self.assertEqual(data_table(parse_chart(SALES)).splitlines(),
                         ['     2025  2026', 'ene     3     4', 'feb     5     —'])


@unittest.skipUnless(renderer_available(), 'needs matplotlib')
class RenderChartTest(unittest.TestCase):
    def test_png_at_the_screen_scale(self):
        chart = parse_chart(SALES)
        png, width, height = render_chart(chart, '#202020', False, 2)
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertEqual((width, height), (1120, 640))

    def test_every_type_draws(self):
        for kind in ('bar', 'barh', 'line', 'area', 'scatter', 'pie'):
            with self.subTest(kind=kind):
                chart = parse_chart(f'{{"type": "{kind}", "x": ["a", "b"], "values": [1, 2]}}')
                self.assertIsNotNone(render_chart(chart, '#ffffff', True))
