"""ClaudeSession contra tests/fake_claude.py: protocolo, permisos, --resume y errores."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from gi.repository import GLib

from claude_lens.claude import ClaudeSession, is_missing_session
from claude_lens.config import DEFAULT_CONFIG

FAKE = Path(__file__).with_name('fake_claude.py')
MISSING = '00000000-0000-0000-0000-000000000000'


class SessionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log = Path(self._tmp.name) / 'argv.log'
        self._env = {k: os.environ.get(k) for k in ('CLAUDE_LENS_CLAUDE', 'FAKE_CLAUDE_LOG')}
        os.environ['CLAUDE_LENS_CLAUDE'] = str(FAKE)
        os.environ['FAKE_CLAUDE_LOG'] = str(self.log)
        self.events = []
        self.loop = GLib.MainLoop()
        self.on_permission = None
        self.session = ClaudeSession(dict(DEFAULT_CONFIG, workdir=self._tmp.name), self._on_event)

    def tearDown(self):
        self.session.stop()
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def _on_event(self, event):
        self.events.append(event)
        if event['type'] == 'control_request' and self.on_permission:
            self.on_permission(event)
        if event['type'] in ('result', '_exit'):
            self.loop.quit()

    def run_loop(self, ms):
        """Correr el loop hasta que _on_event lo corte o pasen ms milisegundos."""
        def expire():
            self.loop.quit()
            return GLib.SOURCE_REMOVE
        timeout = GLib.timeout_add(ms, expire)
        self.loop.run()
        if GLib.main_context_default().find_source_by_id(timeout):
            GLib.source_remove(timeout)

    def run_turn(self, content):
        self.events.clear()
        self.session.send(content)
        self.run_loop(10000)
        return self.events[-1]

    def last_argv(self):
        return json.loads(self.log.read_text().splitlines()[-1])

    def text(self):
        return ''.join(e['event']['delta']['text'] for e in self.events
                       if e['type'] == 'stream_event' and e['event']['type'] == 'content_block_delta')

    def test_turn_streams_text_and_records_session(self):
        result = self.run_turn([{'type': 'text', 'text': 'hola'}])
        self.assertEqual(result['subtype'], 'success')
        self.assertEqual(self.text(), 'eco (0 imágenes): hola')
        self.assertTrue(self.session.session_id)
        self.assertEqual(self.session.current_workdir, self._tmp.name)

    def test_safe_defaults_in_argv(self):
        self.run_turn([{'type': 'text', 'text': 'hola'}])
        argv = self.last_argv()
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'default')
        self.assertEqual(argv[argv.index('--permission-prompt-tool') + 1], 'stdio')
        self.assertIn('--strict-mcp-config', argv)
        self.assertEqual(argv[argv.index('--allowedTools') + 1], ','.join(DEFAULT_CONFIG['auto_allow']))
        self.assertNotIn('--resume', argv)

    def test_permission_allow_and_deny(self):
        for allow, reply in ((True, 'permitido'), (False, 'denegado')):
            self.on_permission = lambda e, allow=allow: self.session.answer_permission(
                e['request_id'], allow, e['request']['input'])
            result = self.run_turn([{'type': 'text', 'text': 'PERMISO'}])
            self.assertEqual(result['result'], reply)

    def test_same_process_keeps_conversation(self):
        self.run_turn([{'type': 'text', 'text': 'uno'}])
        first = self.session.session_id
        self.run_turn([{'type': 'text', 'text': 'dos'}])
        self.assertEqual(self.session.session_id, first)
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

    def test_reset_resumes_session(self):
        self.session.reset('sesion-guardada', self._tmp.name)
        self.run_turn([{'type': 'text', 'text': 'hola'}])
        argv = self.last_argv()
        self.assertEqual(argv[argv.index('--resume') + 1], 'sesion-guardada')
        self.assertEqual(self.session.session_id, 'sesion-guardada')

    def test_missing_session(self):
        self.session.reset(MISSING)
        result = self.run_turn([{'type': 'text', 'text': 'hola'}])
        self.assertTrue(result['is_error'])
        self.assertTrue(is_missing_session(' '.join(result['errors'])))

    def test_stop_discards_old_events(self):
        self.session.send([{'type': 'text', 'text': 'hola'}])
        self.session.stop()
        self.run_loop(500)
        self.assertEqual(self.events, [])

    def test_missing_binary_raises(self):
        os.environ['CLAUDE_LENS_CLAUDE'] = '/no/existe/claude'
        with self.assertRaises(OSError):
            self.session.send([{'type': 'text', 'text': 'hola'}])


if __name__ == '__main__':
    unittest.main()
