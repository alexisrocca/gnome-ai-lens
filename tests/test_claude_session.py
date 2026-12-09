"""ClaudeSession against tests/fake_claude.py: protocol, permissions, --resume and errors."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from support import run_until

from gnome_ai_lens.claude import ClaudeSession, is_missing_session
from gnome_ai_lens.config import DEFAULT_CONFIG

from gi.repository import GLib

FAKE = Path(__file__).with_name('fake_claude.py')
MISSING = '00000000-0000-0000-0000-000000000000'


class SessionCase(unittest.TestCase):
    """A ClaudeSession against the fake claude, with a GLib loop to wait for events."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log = Path(self._tmp.name) / 'argv.log'
        self._env = {k: os.environ.get(k) for k in ('GNOME_AI_LENS_CLAUDE', 'FAKE_CLAUDE_LOG')}
        os.environ['GNOME_AI_LENS_CLAUDE'] = str(FAKE)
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
        """Run the loop until _on_event stops it or ms milliseconds pass."""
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


class SessionTest(SessionCase):
    def test_turn_streams_text_and_records_session(self):
        result = self.run_turn([{'type': 'text', 'text': 'hello'}])
        self.assertEqual(result['subtype'], 'success')
        self.assertEqual(self.text(), 'echo (0 images): hello')
        self.assertTrue(self.session.session_id)
        self.assertEqual(self.session.current_workdir, self._tmp.name)

    def test_safe_defaults_in_argv(self):
        self.run_turn([{'type': 'text', 'text': 'hello'}])
        argv = self.last_argv()
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'default')
        self.assertEqual(argv[argv.index('--permission-prompt-tool') + 1], 'stdio')
        self.assertIn('--strict-mcp-config', argv)
        self.assertEqual(argv[argv.index('--allowedTools') + 1], ','.join(DEFAULT_CONFIG['auto_allow']))
        self.assertNotIn('--resume', argv)

    def test_permission_allow_and_deny(self):
        for allow, reply in ((True, 'allowed'), (False, 'denied')):
            self.on_permission = lambda e, allow=allow: self.session.answer_permission(
                e['request_id'], allow, e['request']['input'])
            result = self.run_turn([{'type': 'text', 'text': 'PERMISSION'}])
            self.assertEqual(result['result'], reply)

    def test_same_process_keeps_conversation(self):
        self.run_turn([{'type': 'text', 'text': 'uno'}])
        first = self.session.session_id
        self.run_turn([{'type': 'text', 'text': 'dos'}])
        self.assertEqual(self.session.session_id, first)
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

    def test_reset_resumes_session(self):
        self.session.reset('sesion-guardada', self._tmp.name)
        self.run_turn([{'type': 'text', 'text': 'hello'}])
        argv = self.last_argv()
        self.assertEqual(argv[argv.index('--resume') + 1], 'sesion-guardada')
        self.assertEqual(self.session.session_id, 'sesion-guardada')

    def test_missing_session(self):
        self.session.reset(MISSING)
        result = self.run_turn([{'type': 'text', 'text': 'hello'}])
        self.assertTrue(result['is_error'])
        self.assertTrue(is_missing_session(' '.join(result['errors'])))

    def test_stop_discards_old_events(self):
        self.session.send([{'type': 'text', 'text': 'hello'}])
        self.assertEqual(self.events, [{'type': '_started'}])
        self.events.clear()
        self.session.stop()
        self.run_loop(500)
        self.assertEqual(self.events, [], 'events from a stopped process arrived')

    def test_started_event_once_per_process(self):
        self.run_turn([{'type': 'text', 'text': 'one'}])
        self.assertEqual(self.events[0], {'type': '_started'})
        self.run_turn([{'type': 'text', 'text': 'two'}])
        self.assertNotIn({'type': '_started'}, self.events, 'same process, started again?')

    def test_control_request_answers_reach_their_callback(self):
        self.assertFalse(self.session.request({'subtype': 'get_settings'}, self.fail),
                         'sent with no process running')
        self.session.ensure_started()
        answers = []
        self.session.request({'subtype': 'get_context_usage'}, answers.append)
        self.session.request({'subtype': 'get_settings'}, answers.append)
        self.assertTrue(run_until(lambda: len(answers) == 2), 'no answers')
        self.assertEqual(answers[0]['maxTokens'], 200_000)
        self.assertEqual(answers[1], {'applied': {'effort': 'high'}})
        self.assertFalse(any(e['type'] == 'control_response' for e in self.events),
                         'answers to our requests must not reach on_event')

    def test_pending_callbacks_are_dropped_on_stop(self):
        self.session.ensure_started()
        self.session.request({'subtype': 'get_settings'}, self.fail)
        self.session.stop()
        self.run_loop(500)

    def test_missing_binary_raises(self):
        os.environ['GNOME_AI_LENS_CLAUDE'] = '/does/not/exist/claude'
        with self.assertRaises(OSError):
            self.session.send([{'type': 'text', 'text': 'hello'}])


class IdleTest(SessionCase):
    """Idle timeout: frees the process and the next message resumes the session."""

    IDLE_MINUTES = 0.005  # 300 ms

    def setUp(self):
        super().setUp()
        self.session.config['idle_minutes'] = self.IDLE_MINUTES

    def test_closes_after_idle_without_exit_event(self):
        self.run_turn([{'type': 'text', 'text': 'hello'}])
        session_id = self.session.session_id
        self.assertTrue(self.session.running())
        self.events.clear()
        self.run_loop(1500)
        self.assertFalse(self.session.running(), 'still running after the idle timeout')
        self.assertEqual(self.session.session_id, session_id, 'lost the session')
        self.assertEqual(self.events, [], 'closing it on purpose must not emit anything (not even _exit)')

    def test_resumes_with_context_after_idle(self):
        self.run_turn([{'type': 'text', 'text': 'first'}])
        session_id = self.session.session_id
        self.run_loop(1500)
        self.assertFalse(self.session.running())
        result = self.run_turn([{'type': 'text', 'text': 'HISTORY'}])
        self.assertEqual(result['subtype'], 'success')
        argv = self.last_argv()
        self.assertEqual(argv[argv.index('--resume') + 1], session_id)
        self.assertEqual(self.text(), 'history: first', 'does not remember the conversation')
        self.assertEqual(self.session.current_workdir, self._tmp.name, 'resumed in a different directory')

    def test_never_closes_during_a_turn_or_pending_permission(self):
        pending = []
        self.on_permission = lambda event: (pending.append(event), self.loop.quit())
        self.session.send([{'type': 'text', 'text': 'PERMISSION'}])
        self.run_loop(10000)
        self.assertTrue(pending, 'the permission request never arrived')
        self.run_loop(1500)  # much longer than the idle timeout, with the permission request pending
        self.assertTrue(self.session.running(), 'closed with an unanswered permission request')
        request = pending[0]
        self.events.clear()
        self.session.answer_permission(request['request_id'], True, request['request']['input'])
        self.run_loop(10000)
        self.assertEqual(self.events[-1]['type'], 'result')
        self.assertEqual(self.text(), 'allowed')
        self.run_loop(1500)
        self.assertFalse(self.session.running(), 'not closed after the turn ended')

    def test_prestarted_process_also_closes(self):
        self.session.ensure_started()
        self.run_loop(1500)
        self.assertFalse(self.session.running())

    def test_zero_means_never(self):
        self.session.config['idle_minutes'] = 0
        self.run_turn([{'type': 'text', 'text': 'hello'}])
        self.run_loop(800)
        self.assertTrue(self.session.running())


if __name__ == '__main__':
    unittest.main()
