import re
import unittest

from claude_lens.markdown import inline_markup, markdown_blocks, text_markup  # noqa: I001 (fija versiones de gi)
from gi.repository import Pango


def assert_valid_markup(test, markup):
    # Gtk.Label resuelve <a>; Pango solo valida el resto.
    try:
        Pango.parse_markup(re.sub(r'</?a\b[^>]*>', '', markup), -1, '\u0000')
    except Exception as error:  # noqa: BLE001 - mostrar el markup que falló
        test.fail(f'markup inválido {markup!r}: {error}')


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

    def test_table_becomes_code(self):
        blocks = markdown_blocks('intro\n| a | b |\n|---|---|\n| 1 | 2 |\nfin')
        self.assertEqual([kind for kind, _ in blocks], ['text', 'code', 'text'])
        self.assertTrue(blocks[1][1].startswith('| a | b |'))

    def test_empty(self):
        self.assertEqual(markdown_blocks(''), [])


if __name__ == '__main__':
    unittest.main()
