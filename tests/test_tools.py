import unittest

from gnome_ai_lens.claude.tools import (
    DEFAULT_ICON,
    clip,
    todo_items,
    tool_detail,
    tool_diff,
    tool_icon,
    tool_result_images,
    tool_result_text,
    tool_title,
)


class ToolDetailTest(unittest.TestCase):
    def test_bash(self):
        self.assertEqual(tool_detail('Bash', {'command': 'ls -la'}), 'ls -la')

    def test_edit_shows_change(self):
        detail = tool_detail('Edit', {'file_path': '/a', 'old_string': 'x', 'new_string': 'y'})
        self.assertEqual(detail, '/a\n− x\n+ y')

    def test_write_shows_path_and_start(self):
        self.assertEqual(tool_detail('Write', {'file_path': '/a', 'content': 'hello'}), '/a\nhello')

    def test_url_query_pattern(self):
        self.assertEqual(tool_detail('WebFetch', {'url': 'https://x'}), 'https://x')
        self.assertEqual(tool_detail('Grep', {'pattern': 'foo', 'path': '/src'}), 'foo\n/src')

    def test_unknown_tool_is_json(self):
        self.assertIn('"x": 1', tool_detail('Otra', {'x': 1}))


class ToolResultTest(unittest.TestCase):
    def test_string_and_blocks(self):
        self.assertEqual(tool_result_text('ok'), 'ok')
        self.assertEqual(tool_result_text([{'type': 'text', 'text': 'a'}, {'type': 'text', 'text': 'b'}]),
                         'a\nb')
        self.assertEqual(tool_result_text(None), '')


class ClipTest(unittest.TestCase):
    def test_nested(self):
        clipped = clip({'a': 'x' * 10, 'b': ['y' * 10, 3]}, limit=4)
        self.assertEqual(clipped, {'a': 'xxxx…', 'b': ['yyyy…', 3]})

    def test_short_untouched(self):
        self.assertEqual(clip('hello'), 'hello')


if __name__ == '__main__':
    unittest.main()


class ToolTitleTest(unittest.TestCase):
    def test_known_tools_read_as_actions(self):
        self.assertEqual(tool_title('Bash'), 'Ejecutar un comando')
        self.assertEqual(tool_icon('Bash'), 'utilities-terminal-symbolic')

    def test_mcp_tools_name_their_server(self):
        self.assertEqual(tool_title('mcp__github__create_issue'), 'create_issue (github)')

    def test_unknown_tools_keep_their_name(self):
        self.assertEqual(tool_title('Frobnicate'), 'Frobnicate')
        self.assertEqual(tool_icon('Frobnicate'), DEFAULT_ICON)


class ToolDiffTest(unittest.TestCase):
    def test_edit_is_a_unified_diff(self):
        lines = tool_diff('Edit', {'old_string': 'a\nb\nc', 'new_string': 'a\nB\nc'})
        self.assertIn('-b', lines)
        self.assertIn('+B', lines)
        self.assertTrue(lines[0].startswith('@@'))

    def test_write_is_all_added(self):
        self.assertEqual(tool_diff('Write', {'content': 'x\ny'}), ['+x', '+y'])

    def test_codex_diff_without_headers(self):
        diff = '--- a/f\n+++ b/f\n@@ -1 +1 @@\n-x\n+y'
        self.assertEqual(tool_diff('Edit', {'diff': diff}), ['@@ -1 +1 @@', '-x', '+y'])

    def test_other_tools_have_none(self):
        self.assertIsNone(tool_diff('Bash', {'command': 'ls'}))


class ToolImagesTest(unittest.TestCase):
    def test_images_in_a_result(self):
        content = [{'type': 'text', 'text': 'x'},
                   {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg',
                                                'data': 'aGk='}},
                   'not a block']
        self.assertEqual(tool_result_images(content), [('image/jpeg', b'hi')])
        self.assertEqual(tool_result_images('text'), [])


class TodoTest(unittest.TestCase):
    def test_states_and_active_form(self):
        data = {'todos': [{'content': 'Leer', 'status': 'completed'},
                          {'content': 'Arreglar', 'status': 'in_progress', 'activeForm': 'Arreglando'},
                          {'content': 'Probar', 'status': 'raro'}]}
        self.assertEqual(todo_items(data), [('Leer', 'completed'), ('Arreglando', 'in_progress'),
                                            ('Probar', 'pending')])
