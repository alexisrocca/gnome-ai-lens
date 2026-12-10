import struct
import unittest

from gnome_ai_lens.rendering.latex_image import boxed_parts, render_png, renderer_available
from gnome_ai_lens.rendering.latex_markup import split_lines, to_markup

from gi.repository import GdkPixbuf, Pango

FORMULA = r'v_{med} = \frac{\Delta x}{\Delta t} = \frac{x_f - x_i}{t_f - t_i}'


class ToMarkupTest(unittest.TestCase):
    def check(self, latex, expected, display=False):
        markup = to_markup(latex, display)
        Pango.parse_markup(markup, -1, '\u0000')  # valid markup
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

    def test_boxed_is_bold(self):
        self.check(r't \approx \boxed{17{,}1\,\text{s}}', '<i>t</i> ≈ <b>17,1\u2009s</b>')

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


@unittest.skipUnless(renderer_available(), 'matplotlib not installed')
class RenderTest(unittest.TestCase):
    def test_png_size_matches_header(self):
        png, width, height = render_png(FORMULA, '#ffffff', scale=1)
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertEqual(struct.unpack('>II', png[16:24]), (width, height))
        double = render_png(FORMULA, '#ffffff', scale=2)
        self.assertAlmostEqual(double[1] / width, 2, delta=0.1)

    @staticmethod
    def pixbuf(png):
        loader = GdkPixbuf.PixbufLoader.new_with_type('png')
        loader.write(png)
        loader.close()
        return loader.get_pixbuf()

    @staticmethod
    def alpha(pixbuf, x, y):
        offset = y * pixbuf.get_rowstride() + x * pixbuf.get_n_channels() + 3
        return pixbuf.get_pixels()[offset]

    def test_transparent_background(self):
        pixbuf = self.pixbuf(render_png('x', '#ffffff')[0])
        self.assertTrue(pixbuf.get_has_alpha())
        self.assertEqual(self.alpha(pixbuf, 0, 0), 0)

    def test_nothing_touches_the_edges(self):
        """Nothing must be clipped: the image edges have to stay transparent."""
        formulas = [r'v_{med} = \frac{1000\ \text{m}}{5.90\ \text{s}} \approx 169\ \text{m/s}',
                    FORMULA, r'\sqrt{a^2+b^2}', r'\int_0^1 f(x)\,dx',
                    r'\left( \frac{a}{b} \right)^2', 'T', r'\sum_{i=1}^{n} i^2', 'g']
        for latex in formulas:
            for scale in (1, 2):
                png, width, height = render_png(latex, '#ffffff', scale)
                pixbuf = self.pixbuf(png)
                edge = ([(x, 0) for x in range(width)] + [(x, height - 1) for x in range(width)]
                        + [(0, y) for y in range(height)] + [(width - 1, y) for y in range(height)])
                inked = [point for point in edge if self.alpha(pixbuf, *point)]
                self.assertEqual(inked, [], f'{latex!r} at scale {scale} touches the edge')

    def test_boxed(self):
        """mathtext does not know \\boxed: the parts are drawn side by side, with a frame
        around the boxed one."""
        latex = r't=\frac{200\,\text{m}}{11{,}70\,\text{m/s}} \approx \boxed{17{,}1\,\text{s}}'
        self.assertEqual(boxed_parts(latex), [
            (r't=\frac{200\,\text{m}}{11{,}70\,\text{m/s}} \approx', False),
            (r'17{,}1\,\text{s}', True)])
        self.assertEqual(boxed_parts(r'\frac{\boxed{a}}{b}'), [(r'\frac{{a}}{b}', False)])
        plain = render_png(latex.replace(r'\boxed', ''), '#ffffff')
        boxed = render_png(latex, '#ffffff')
        self.assertIsNotNone(boxed)
        self.assertGreater(boxed[1], plain[1])  # wider: the frame
        self.assertGreater(boxed[2], plain[2] - 1)
        self.assertIsNotNone(render_png(r'\boxed{x^2}'))

    def test_cached(self):
        self.assertIs(render_png('x^2', '#000000'), render_png('x^2', '#000000'))

    def test_unsupported_returns_none(self):
        self.assertIsNone(render_png(r'\begin{aligned} a \end{aligned}'))
        self.assertIsNone(render_png(r'\frac{a}'))
        self.assertIsNone(render_png(''))


if __name__ == '__main__':
    unittest.main()
