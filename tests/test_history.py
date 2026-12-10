import datetime
import json
import tempfile
import time
import unittest
from pathlib import Path

from gnome_ai_lens.claude.prompts import QUICK_ACTIONS
from gnome_ai_lens.conversation.history import History, conversation_title
from gnome_ai_lens.ui.formatting import when


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.history = History(self.dir)

    def tearDown(self):
        self._tmp.cleanup()

    def test_empty_conversation_is_not_saved(self):
        conversation = self.history.new()
        conversation.save()
        self.assertEqual(list(self.dir.iterdir()) if self.dir.exists() else [], [])

    def test_roundtrip(self):
        conversation = self.history.new()
        conversation.title = 'Prueba'
        conversation.session_id = 'abc'
        conversation.workdir = '/tmp'
        image = conversation.save_image(b'\x89PNG fake')
        conversation.add({'kind': 'user', 'text': 'hola', 'images': [{'file': image, 'source': 'X'}]})
        conversation.add({'kind': 'assistant', 'text': 'chau'})

        [loaded] = self.history.load_all()
        self.assertEqual((loaded.id, loaded.title, loaded.session_id, loaded.workdir),
                         (conversation.id, 'Prueba', 'abc', '/tmp'))
        self.assertEqual(loaded.items, conversation.items)
        self.assertEqual((loaded.media_dir / image).read_bytes(), b'\x89PNG fake')
        self.assertEqual(json.loads(conversation.path.read_text())['version'], 1)

    def test_sorted_newest_first_and_skips_broken_files(self):
        old = self.history.new()
        old.add({'kind': 'note', 'text': 'vieja'})
        old.updated = time.time() - 100
        old.save(touch=False)
        new = self.history.new()
        new.add({'kind': 'note', 'text': 'nueva'})
        (self.dir / 'roto.json').write_text('{no es json')
        with self.assertLogs('gnome_ai_lens.conversation.history', 'WARNING'):
            self.assertEqual([c.id for c in self.history.load_all()], [new.id, old.id])

    def test_delete_and_clear(self):
        first = self.history.new()
        first.save_image(b'x')
        first.add({'kind': 'note', 'text': 'a'})
        second = self.history.new()
        second.add({'kind': 'note', 'text': 'b'})
        first.delete()
        self.assertFalse(first.path.exists() or first.media_dir.exists())
        self.history.clear()
        self.assertEqual(self.history.load_all(), [])

    def test_matches(self):
        conversation = self.history.new()
        conversation.title = 'Error de nginx'
        conversation.items = [{'kind': 'assistant', 'text': 'Reinicie el servicio'}]
        self.assertTrue(conversation.matches(''))
        self.assertTrue(conversation.matches('nginx'))
        self.assertTrue(conversation.matches('reinicie'))
        self.assertFalse(conversation.matches('postgres'))

    def test_transcript(self):
        conversation = self.history.new()
        conversation.items = [
            {'kind': 'user', 'text': 'qué es', 'images': [{'file': 'a.png'}]},
            {'kind': 'tool', 'name': 'Bash', 'input': {'command': 'ls\nmás'}},
            {'kind': 'permission', 'request': {}, 'verdict': 'Permitido'},
            {'kind': 'assistant', 'text': 'es X'},
            {'kind': 'user', 'text': 'nuevo'},
        ]
        self.assertEqual(conversation.transcript(upto=4),
                         'Usuario: [1 captura(s)] qué es\n\n[Claude usó Bash: ls]\n\nClaude: es X')
        self.assertEqual(len(conversation.transcript(limit=10)), 10)


class TitleTest(unittest.TestCase):
    def test_first_line_of_text(self):
        self.assertEqual(conversation_title('Hola\nmundo', []), 'Hola')

    def test_quick_action_uses_source(self):
        label, prompt = QUICK_ACTIONS[0]
        self.assertEqual(conversation_title(prompt, [('/a.png', 'Firefox')]), f'{label} · Firefox')

    def test_only_capture(self):
        self.assertEqual(conversation_title('', [('/a.png', 'Firefox')]), 'Captura de Firefox')
        self.assertEqual(conversation_title('', [('/a.png', '')]), 'Captura de pantalla')


class WhenTest(unittest.TestCase):
    def ts(self, *date):
        return datetime.datetime(*date).timestamp()

    def test_labels(self):
        today = datetime.date(2026, 12, 8)
        self.assertEqual(when(self.ts(2026, 12, 8, 19, 5), today), 'Hoy 19:05')
        self.assertEqual(when(self.ts(2026, 12, 7, 8, 0), today), 'Ayer 08:00')
        self.assertEqual(when(self.ts(2026, 3, 1, 12, 0), today), '1 mar')
        self.assertEqual(when(self.ts(2025, 12, 31, 12, 0), today), '31 dic 2025')


if __name__ == '__main__':
    unittest.main()


class MarkdownExportTest(unittest.TestCase):
    def test_conversation_as_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            conv = History(tmp).new()
            conv.title = 'Error 502'
            name = conv.save_media(b'jpg', 'image/jpeg')
            self.assertTrue(name.endswith('.jpg'))
            conv.items = [
                {'kind': 'user', 'text': '¿Qué es?\nAyuda',
                 'images': [{'file': 'a.png', 'source': 'Firefox'}]},
                {'kind': 'thinking', 'text': 'privado'},
                {'kind': 'tool', 'name': 'Bash', 'input': {'command': 'curl x'}, 'output': '',
                 'error': True},
                {'kind': 'tool', 'name': 'TodoWrite', 'input': {'todos': [
                    {'content': 'Ver', 'status': 'completed'},
                    {'content': 'Arreglar', 'status': 'pending'}]}},
                {'kind': 'assistant', 'text': 'Es un **gateway** caído.'},
                {'kind': 'error', 'text': 'Overloaded'}]
            text = conv.to_markdown('Claude', 'Error_archivos')
        self.assertTrue(text.startswith('# Error 502\n'))
        self.assertIn('![Firefox](Error_archivos/a.png)', text)
        self.assertIn('> ¿Qué es?\n> Ayuda', text)
        self.assertIn('- *Ejecutar un comando* (error): `curl x`', text)
        self.assertIn('- [x] Ver\n- [ ] Arreglar', text)
        self.assertIn('**Claude**\n\nEs un **gateway** caído.', text)
        self.assertIn('> **Error:** Overloaded', text)
        self.assertNotIn('privado', text, 'the reasoning is not exported')
