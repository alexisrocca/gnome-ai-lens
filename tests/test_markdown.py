import re
import unittest

from gnome_ai_lens.rendering.markdown import (
    PARAGRAPH_GAP,
    inline_markup,
    markdown_blocks,
    parse_table,
    text_markup,
)

from gi.repository import Pango


def assert_valid_markup(test, markup):
    # Gtk.Label handles <a>; Pango only validates the rest.
    try:
        Pango.parse_markup(re.sub(r'</?a\b[^>]*>', '', markup), -1, '\u0000')
    except Exception as error:  # noqa: BLE001 - show the markup that failed
        test.fail(f'invalid markup {markup!r}: {error}')


class InlineMarkupTest(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(inline_markup('**a** *b*'), '<b>a</b> <i>b</i>')

    def test_code_is_escaped_and_not_formatted(self):
        self.assertEqual(inline_markup('`<x> & **y**`'), '<tt>&lt;x&gt; &amp; **y**</tt>')

    def test_link_with_query_string(self):
        markup = inline_markup('[ej](https://ej.com?a=1&b=2)')
        self.assertEqual(markup, '<a href="https://ej.com?a=1&amp;b=2">ej</a>')

    def test_no_false_italics(self):
        for text in ('2*3*4', 'snake_case_name', 'a * b * c'):
            self.assertNotIn('<i>', inline_markup(text), text)

    def test_escapes_html(self):
        self.assertEqual(inline_markup('<b>no</b>'), '&lt;b&gt;no&lt;/b&gt;')


class TextMarkupTest(unittest.TestCase):
    def test_lines(self):
        markup = text_markup('# Título\n- uno\n  - dos\n> cita\n---')
        self.assertEqual(markup.split('\n'), [
            '<b>Título</b>', '•  uno', '    •  dos', '<i>cita</i>', '―――'])
        assert_valid_markup(self, markup)

    def test_paragraphs_are_apart_by_half_a_line(self):
        markup = text_markup('uno\n\n\ndos\n \ntres')
        self.assertEqual(markup.split('\n'), ['uno', PARAGRAPH_GAP, 'dos', PARAGRAPH_GAP, 'tres'])
        assert_valid_markup(self, markup)

    def test_everything_together_is_valid(self):
        assert_valid_markup(self, text_markup(
            'Texto **negrita** *itálica* `código <x>` [link](https://a.b?c=1&d=2)\n- **ítem** con `x`'))


class BlocksTest(unittest.TestCase):
    def test_fenced_code(self):
        self.assertEqual(markdown_blocks('antes\n```bash\nls -la\n```\ndespués'),
                         [('text', 'antes'), ('code', 'ls -la'), ('text', 'después')])

    def test_unclosed_fence_while_streaming(self):
        self.assertEqual(markdown_blocks('hola\n```py\nprint(1)'),
                         [('text', 'hola'), ('code', 'print(1)')])

    def test_table_is_its_own_block(self):
        blocks = markdown_blocks('intro\n| a | b |\n|---|---|\n| 1 | 2 |\nfin')
        self.assertEqual([kind for kind, _ in blocks], ['text', 'table', 'text'])
        self.assertTrue(blocks[1][1].startswith('| a | b |'))

    def test_table_cells_and_alignment(self):
        header, aligns, rows = parse_table('| a | b | c |\n|:--|:-:|--:|\n| 1 | x\\|y |\n')
        self.assertEqual(header, ['a', 'b', 'c'])
        self.assertEqual(aligns, ['left', 'center', 'right'])
        self.assertEqual(rows, [['1', 'x|y', '']])

    def test_code_keeps_its_language(self):
        [(kind, code)] = markdown_blocks('```Python\nx = 1\n```')
        self.assertEqual((kind, code, code.language), ('code', 'x = 1', 'python'))

    def test_empty(self):
        self.assertEqual(markdown_blocks(''), [])


class MathBlocksTest(unittest.TestCase):
    def test_display_math_on_its_own_line(self):
        text = 'Es:\n$$v = \\frac{x}{t}$$\ndonde $x$ es la posición.'
        self.assertEqual(markdown_blocks(text), [
            ('text', 'Es:'), ('math', 'v = \\frac{x}{t}'), ('text', 'donde $x$ es la posición.')])

    def test_multiline_brackets_and_environments(self):
        self.assertEqual(markdown_blocks('$$\na = b\n$$'), [('math', 'a = b')])
        self.assertEqual(markdown_blocks('\\[ E = mc^2 \\]'), [('math', 'E = mc^2')])
        env = '\\begin{aligned}\na &= b\n\\end{aligned}'
        self.assertEqual(markdown_blocks(env + '\nfin'), [('math', env), ('text', 'fin')])

    def test_text_after_closing(self):
        self.assertEqual(markdown_blocks('$$x$$.'), [('math', 'x'), ('text', '.')])

    def test_unclosed_while_streaming_is_code(self):
        self.assertEqual(markdown_blocks('hola\n$$\\frac{a}'),
                         [('text', 'hola'), ('code', '$$\\frac{a}')])

    def test_not_inside_code(self):
        self.assertEqual(markdown_blocks('```\n$$x$$\n```'), [('code', '$$x$$')])


class InlineMathTest(unittest.TestCase):
    def test_dollars_and_parens(self):
        self.assertEqual(inline_markup('donde $x_f$ final'), 'donde <i>x</i><sub><i>f</i></sub> final')
        self.assertEqual(inline_markup('y \\(\\alpha\\) acá'), 'y α acá')
        self.assertEqual(inline_markup('en $$a^2$$ ok'), 'en <i>a</i><sup>2</sup> ok')

    def test_prices_are_not_math(self):
        for text in ('cuesta $5 y $10', 'US$5 o US$6', 'de $ 5 a $ 10'):
            self.assertEqual(inline_markup(text), text)

    def test_code_wins_over_math(self):
        self.assertEqual(inline_markup('`$x$`'), '<tt>$x$</tt>')

    def test_math_with_markdown_characters(self):
        markup = inline_markup('**ojo**: $a*b*c$')
        self.assertTrue(markup.startswith('<b>ojo</b>: '))
        assert_valid_markup(self, markup)


if __name__ == '__main__':
    unittest.main()


class MediaBlocksTest(unittest.TestCase):
    def test_image_alone_on_its_line(self):
        self.assertEqual(markdown_blocks('Mirá:\n![Uso de CPU](/tmp/cpu.png "título")\nListo.'),
                         [('text', 'Mirá:'), ('image', ('Uso de CPU', '/tmp/cpu.png')),
                          ('text', 'Listo.')])

    def test_image_inside_a_sentence_stays_text(self):
        self.assertEqual(markdown_blocks('ver ![x](/a.png) acá')[0][0], 'text')

    def test_chart_block(self):
        self.assertEqual(markdown_blocks('```chart\n{"values": [1]}\n```'),
                         [('chart', '{"values": [1]}')])

    def test_chart_still_arriving(self):
        self.assertEqual(markdown_blocks('Te muestro:\n```chart\n{"val'),
                         [('text', 'Te muestro:'), ('chart-pending', '')])

    def test_other_languages_are_code(self):
        self.assertEqual(markdown_blocks('```python\nx = 1\n```'), [('code', 'x = 1')])
