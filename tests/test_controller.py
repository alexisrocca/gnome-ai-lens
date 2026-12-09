"""ConversationController against the fake claude, with a view that only records.

Tests all the conversation logic without a display: messages, replies, tools,
permissions, errors, history and lost sessions.
"""

import os
import tempfile
import unittest
from pathlib import Path

from support import MISSING_SESSION, FakeClaude, run_until

from gnome_ai_lens.claude.usage import ContextUsage
from gnome_ai_lens.config import DEFAULT_CONFIG
from gnome_ai_lens.conversation import ConversationController, History

from gi.repository import GdkPixbuf


class RecordingView:
    """Implements ConversationView by recording each call as (method, *arguments)."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))

    def named(self, name):
        return [call[1:] for call in self.calls if call[0] == name]


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeClaude().__enter__()
        self.addCleanup(self.fake.__exit__, None, None, None)
        self.history = History(self.fake.dir / 'history')
        self.view = RecordingView()
        config = dict(DEFAULT_CONFIG, workdir=str(self.fake.dir))
        self.controller = ConversationController(config, self.history, self.view)
        self.addCleanup(self.controller.shutdown)

    def turn(self, text, attachments=()):
        self.assertTrue(self.controller.send(text, attachments))
        self.assertTrue(run_until(lambda: not self.controller.busy), 'the turn did not finish')

    def kinds(self):
        return [item['kind'] for item in self.controller.conversation.items]

    def test_reply_is_shown_and_saved(self):
        self.turn('hello')
        conv = self.controller.conversation
        self.assertEqual(self.kinds(), ['user', 'assistant'])
        self.assertEqual(conv.items[1]['text'], 'echo (0 images): hello')
        self.assertEqual(''.join(c[0] for c in self.view.named('append_reply')), 'echo (0 images): hello')
        self.assertEqual(len(self.view.named('begin_reply')), len(self.view.named('end_reply')))
        self.assertEqual(conv.title, 'hello')
        self.assertTrue(conv.session_id)
        self.assertEqual([c.id for c in self.history.load_all()], [conv.id], 'it was not saved')
        self.assertEqual(self.view.named('notify')[-1], ('Claude respondió', 'echo (0 images): hello'))

    def test_status_while_thinking_and_idle_after(self):
        self.controller.send('hello')
        self.assertEqual(self.view.named('show_status')[-1], (True, 'Pensando…', True))
        run_until(lambda: not self.controller.busy)
        self.assertEqual(self.view.named('show_status')[-1], (False, None, False))
        writing = [s for s in self.view.named('show_status') if s[1] == 'Escribiendo…']
        self.assertTrue(writing and not any(inline for _busy, _text, inline in writing),
                        'no inline indicator while text is arriving')

    def test_capture_goes_with_its_source(self):
        shot = self.fake.dir / 'shot.png'
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 40, 30)
        pixbuf.fill(0xffffffff)
        pixbuf.savev(str(shot), 'png', [], [])
        self.turn('', [(str(shot), 'Firefox — Error 502')])
        conv = self.controller.conversation
        user, reply = conv.items
        self.assertTrue((conv.media_dir / user['images'][0]['file']).exists())
        self.assertIn('echo (1 images): [Captura de pantalla de «Firefox — Error 502»]', reply['text'])
        self.assertEqual(conv.title, 'Captura de Firefox — Error 502')

    def test_unreadable_capture_is_an_error(self):
        self.assertFalse(self.controller.send('look', [('/does/not/exist.png', '')]))
        self.assertFalse(self.controller.busy)
        self.assertEqual(self.kinds(), ['error'])

    def test_permission_allowed(self):
        self.controller.send('PERMISSION')
        self.assertTrue(run_until(lambda: self.view.named('ask_permission')))
        request_id, request = self.view.named('ask_permission')[0]
        self.assertEqual(request['tool_name'], 'Bash')
        self.assertEqual(self.view.named('show_status')[-1], (True, 'Esperando tu permiso', False))
        self.controller.answer_permission(request_id, True)
        run_until(lambda: not self.controller.busy)
        items = self.controller.conversation.items
        self.assertEqual(self.kinds(), ['user', 'permission', 'tool', 'assistant'])
        self.assertEqual(items[1]['verdict'], 'Permitido')
        self.assertEqual(items[2]['output'], 'hecho')
        self.assertEqual(items[3]['text'], 'allowed')
        self.assertEqual(self.view.named('finish_tool')[0][1:], ('hecho', False))

    def test_permission_denied(self):
        self.controller.send('PERMISSION')
        run_until(lambda: self.view.named('ask_permission'))
        self.controller.answer_permission(self.view.named('ask_permission')[0][0], False)
        run_until(lambda: not self.controller.busy)
        items = self.controller.conversation.items
        self.assertEqual(items[1]['verdict'], 'Denegado')
        self.assertTrue(items[2]['error'])
        self.assertEqual(items[3]['text'], 'denied')

    def test_busy_refuses_a_second_message(self):
        self.controller.send('one')
        self.assertFalse(self.controller.send('two'))
        run_until(lambda: not self.controller.busy)
        self.assertEqual(self.kinds(), ['user', 'assistant'])

    def test_reopen_resumes_the_session(self):
        self.turn('first')
        first = self.controller.conversation
        self.controller.new_conversation()
        self.assertEqual(self.view.named('show_conversation')[-1], (self.controller.conversation,))
        self.turn('another')
        self.controller.open_conversation(first)
        self.turn('HISTORY')
        argv = self.fake.last_argv()
        self.assertEqual(argv[argv.index('--resume') + 1], first.session_id)
        self.assertEqual(first.items[-1]['text'], 'history: first')

    def test_lost_session_continues_with_transcript(self):
        self.turn('first')
        conv = self.controller.conversation
        conv.session_id = MISSING_SESSION
        self.controller.new_conversation()
        self.controller.open_conversation(conv)
        self.turn('second')
        self.assertEqual(self.kinds(), ['user', 'assistant', 'user', 'note', 'assistant'])
        reply = conv.items[-1]['text']
        self.assertIn('Contexto:', reply)
        self.assertIn('first', reply)
        self.assertIn('second', reply)
        self.assertNotIn(conv.session_id, (None, MISSING_SESSION))

    def test_claude_code_crash_is_reported(self):
        crash = self.fake.dir / 'crash.sh'
        crash.write_text('#!/bin/sh\necho "something went wrong" >&2\nexit 3\n')
        crash.chmod(0o755)
        os.environ['GNOME_AI_LENS_CLAUDE'] = str(crash)  # FakeClaude restores the environment
        self.controller.send('hello')
        self.assertTrue(run_until(lambda: not self.controller.busy))
        error = self.controller.conversation.items[-1]
        self.assertEqual(error['kind'], 'error')
        self.assertIn('something went wrong', error['text'])

    def test_missing_binary_is_reported(self):
        os.environ['GNOME_AI_LENS_CLAUDE'] = str(Path(tempfile.gettempdir()) / 'missing-claude')
        self.assertTrue(self.controller.send('hello'))
        self.assertFalse(self.controller.busy)
        self.assertIn('No se pudo iniciar Claude Code', self.controller.conversation.items[-1]['text'])


    # --- context, usage limits and effort

    def last(self, name):
        calls = self.view.named(name)
        return calls[-1][0] if calls else 'never called'

    def test_context_is_shown_on_start_and_after_each_reply(self):
        self.turn('hello')
        self.assertTrue(run_until(lambda: self.last('show_context') == ContextUsage(21_000, 200_000)),
                        f"context after the reply: {self.view.named('show_context')}")
        self.assertIn((ContextUsage(20_000, 200_000),), self.view.named('show_context'),
                      'not queried when Claude Code started')
        self.turn('again')
        self.assertTrue(run_until(lambda: self.last('show_context') == ContextUsage(22_000, 200_000)))

    def test_context_is_unknown_in_a_new_conversation(self):
        self.turn('hello')
        self.controller.new_conversation()
        self.assertIsNone(self.last('show_context'))

    def test_usage_limits_survive_conversation_changes(self):
        self.turn('hello')
        five_hour, seven_day = self.last('show_limits')
        self.assertEqual((five_hour.window, five_hour.utilization), ('five_hour', 0.5))
        self.assertEqual((seven_day.window, seven_day.utilization), ('seven_day', 0.2))
        self.controller.new_conversation()
        self.assertEqual(self.controller.limits, [five_hour, seven_day])

    def test_effort_in_effect_is_shown_on_start(self):
        self.turn('hello')
        self.assertTrue(run_until(lambda: self.last('show_effort') == 'high'))

    def test_effort_changes_live_and_applies_to_new_processes(self):
        self.turn('hello')
        self.controller.set_effort('low')
        self.assertTrue(run_until(lambda: self.last('show_effort') == 'low'),
                        f"effort shown: {self.view.named('show_effort')}")
        self.assertEqual(self.controller.config['effort'], 'low')
        self.controller.new_conversation()
        self.turn('hello')
        argv = self.fake.last_argv()
        self.assertEqual(argv[argv.index('--effort') + 1], 'low')

    def test_effort_back_to_default(self):
        self.turn('hello')
        self.controller.set_effort('max')
        self.assertTrue(run_until(lambda: self.last('show_effort') == 'max'))
        self.controller.set_effort(None)
        self.assertTrue(run_until(lambda: self.last('show_effort') == 'high'))

    def test_effort_without_a_process_is_shown_as_chosen(self):
        self.controller.set_effort('medium')
        self.assertEqual(self.last('show_effort'), 'medium')
        self.assertEqual(self.controller.config['effort'], 'medium')


if __name__ == '__main__':
    unittest.main()
