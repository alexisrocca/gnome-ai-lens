import struct
import unittest

from claude_lens.latex import render_png, renderer_available, split_lines, to_markup  # noqa: I001
from gi.repository import Pango

FORMULA = r'v_{med} = \frac{\Delta x}{\Delta t} = \frac{x_f - x_i}{t_f - t_i}'


class ToMarkupTest(unittest.TestCase):
    def check(self, latex, expected, display=False):
        markup = to_markup(latex, display)
        Pango.parse_markup(markup, -1, '\u0000')  # markup válido
        self.assertEqual(markup, expected)

    def test_velocity_formula(self):
        self.check(FORMULA, '<i>v</i><sub><i>med</i></sub> = Δ<i>x</i>/Δ<i>t</i> = '
                            '(<i>x</i><sub><i>f</i></sub> − <i>x</i><sub><i>i</i></sub>)/'
                            '(<i>t</i><sub><i>f</i></sub> − <i>t</i><sub><i>i</i></sub>)')

    def test_powers_roots_and_signs(self):
        self.check('E = mc^2', '<i>E</i> = <i>mc</i><sup>2</sup>')
        self.check(r'\sqrt{a^2+b^2}', '√(<i>a</i><sup>2</sup> + <i>b</i><sup>2</sup>)')
        self.check(r'-x + \sqrt[3]{8} \leq 2', '−<i>x</i> + <sup>3</sup>√8 ≤ 2')

    def test_text_symbols_and_sets(self):
        self.check(r'\text{si } x \geq 0', 'si <i>x</i> ≥ 0')
        self.check(r'x \in \mathbb{R}', '<i>x</i> ∈ ℝ')
        self.check(r'\sin\theta < 1', 'sin\u2009θ &lt; 1')
        self.check(r'\left( \frac{a}{b} \right)', '(<i>a</i>/<i>b</i>)')

    def test_unknown_command_keeps_its_name(self):
        self.check(r'\foo', 'foo')

    def test_line_breaks_only_in_display(self):
        self.check(r'a \\ b', '<i>a</i> <i>b</i>')
        self.check(r'a \\ b', '<i>a</i>\n<i>b</i>', display=True)

    def test_never_breaks(self):
        for latex in (r'\frac{', '}}{{', r'\sqrt[', '^', r'\left.', '&<>'):
            Pango.parse_markup(to_markup(latex), -1, '\u0000')


class SplitLinesTest(unittest.TestCase):
    def test_environment(self):
        self.assertEqual(split_lines(r'\begin{aligned} a &= b \\ c &= d \end{aligned}'),
                         ['a  = b', 'c  = d'])

    def test_single_line(self):
        self.assertEqual(split_lines(FORMULA), [FORMULA])


@unittest.skipUnless(renderer_available(), 'sin matplotlib')
class RenderTest(unittest.TestCase):
    def test_png_size_matches_header(self):
        png, width, height = render_png(FORMULA, '#ffffff', scale=1)
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertEqual(struct.unpack('>II', png[16:24]), (width, height))
        double = render_png(FORMULA, '#ffffff', scale=2)
        self.assertAlmostEqual(double[1] / width, 2, delta=0.1)

    def test_transparent_background(self):
        from gi.repository import GdkPixbuf
        png, _, _ = render_png('x', '#ffffff')
        loader = GdkPixbuf.PixbufLoader.new_with_type('png')
        loader.write(png)
        loader.close()
        pixbuf = loader.get_pixbuf()
        self.assertTrue(pixbuf.get_has_alpha())
        self.assertEqual(pixbuf.get_pixels()[3], 0)  # esquina: alfa 0

    def test_nothing_touches_the_edges(self):
        """Que no se corte nada: los bordes de la imagen tienen que quedar transparentes."""
        from gi.repository import GdkPixbuf
        formulas = [r'v_{med} = \frac{1000\ \text{m}}{5.90\ \text{s}} \approx 169\ \text{m/s}',
                    FORMULA, r'\sqrt{a^2+b^2}', r'\int_0^1 f(x)\,dx',
                    r'\left( \frac{a}{b} \right)^2', 'T', r'\sum_{i=1}^{n} i^2', 'g']
        for latex in formulas:
            for scale in (1, 2):
                png, width, height = render_png(latex, '#ffffff', scale)
                loader = GdkPixbuf.PixbufLoader.new_with_type('png')
                loader.write(png)
                loader.close()
                pixbuf = loader.get_pixbuf()
                pixels, channels = pixbuf.get_pixels(), pixbuf.get_n_channels()
                stride = pixbuf.get_rowstride()

                def alpha(x, y):
                    return pixels[y * stride + x * channels + 3]

                edge = ([(x, 0) for x in range(width)] + [(x, height - 1) for x in range(width)]
                        + [(0, y) for y in range(height)] + [(width - 1, y) for y in range(height)])
                inked = [point for point in edge if alpha(*point)]
                self.assertEqual(inked, [], f'{latex!r} a escala {scale} toca el borde')

    def test_cached(self):
        self.assertIs(render_png('x^2', '#000000'), render_png('x^2', '#000000'))

    def test_unsupported_returns_none(self):
        self.assertIsNone(render_png(r'\begin{aligned} a \end{aligned}'))
        self.assertIsNone(render_png(r'\frac{a}'))
        self.assertIsNone(render_png(''))


if __name__ == '__main__':
    unittest.main()
