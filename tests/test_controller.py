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


class ControllerCase(unittest.TestCase):
    """A controller with the fakes, in a history of its own."""

    smart_titles = False

    def setUp(self):
        self.fake = FakeClaude().__enter__()
        self.addCleanup(self.fake.__exit__, None, None, None)
        self.history = History(self.fake.dir / 'history')
        self.view = RecordingView()
        # Titles are tested on their own (TitlesTest): they arrive after the turn.
        config = dict(DEFAULT_CONFIG, workdir=str(self.fake.dir), smart_titles=self.smart_titles)
        self.controller = ConversationController(config, self.history, self.view)
        self.addCleanup(self.controller.shutdown)

    def turn(self, text, attachments=()):
        self.assertTrue(self.controller.send(text, attachments))
        self.assertTrue(run_until(lambda: not self.controller.busy), 'the turn did not finish')

    def kinds(self):
        return [item['kind'] for item in self.controller.conversation.items]

    def last(self, name):
        calls = self.view.named(name)
        return calls[-1][0] if calls else 'never called'


class ControllerTest(ControllerCase):
    """With Claude (the fake claude), the default agent."""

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
        self.assertEqual(self.view.named('finish_tool')[0][1:], ('hecho', False, []))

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



class TitlesTest(ControllerCase):
    """After the first reply the agent writes a short title (titles.py)."""

    smart_titles = True

    def titled(self, conv, title):
        return run_until(lambda: conv.title == title, 5000)

    def test_the_agent_titles_the_conversation_after_the_first_reply(self):
        self.turn('where is the remote control')
        conv = self.controller.conversation
        self.assertTrue(self.titled(conv, 'where is the'), conv.title)
        self.assertEqual(self.history.load_all()[0].title, 'where is the', 'the title was saved')
        self.assertIs(self.view.named('conversation_changed')[-1][0], conv, 'and shown')
        self.turn('and the batteries')
        run_until(lambda: False, 600)  # time for a title, if one were asked
        self.assertEqual(conv.title, 'where is the', 'only after the first reply')

    def test_not_when_turned_off(self):
        self.controller.config['smart_titles'] = False
        self.turn('where is the remote control')
        run_until(lambda: False, 800)
        self.assertEqual(self.controller.conversation.title, 'where is the remote control')

    def test_with_codex(self):
        self.controller.set_provider('codex')
        self.turn('what does this chart say')
        self.assertTrue(self.titled(self.controller.conversation, 'what does this'),
                        self.controller.conversation.title)

    def test_a_conversation_left_meanwhile_keeps_its_title_and_the_view(self):
        self.turn('where is the remote control')
        conv = self.controller.conversation
        self.controller.new_conversation()
        shown = len(self.view.named('conversation_changed'))
        self.assertTrue(self.titled(conv, 'where is the'))
        self.assertEqual(len(self.view.named('conversation_changed')), shown,
                         'the view shows another conversation')


class RichRepliesTest(ControllerCase):
    """Reasoning, retries, attached files, tool images and the model, with Claude."""

    def test_thinking_is_shown_and_saved(self):
        self.turn('THINK')
        self.assertEqual(self.kinds(), ['user', 'thinking', 'assistant'])
        thought = 'First I look at the screen.\nThen I answer.'
        self.assertEqual(self.controller.conversation.items[1]['text'], thought)
        self.assertEqual(''.join(c[0] for c in self.view.named('append_thinking')), thought)
        self.assertEqual(len(self.view.named('begin_thinking')), len(self.view.named('end_thinking')))
        seconds = self.controller.conversation.items[1]['seconds']
        self.assertIsInstance(seconds, int)
        self.assertEqual(self.view.named('end_thinking')[-1], (seconds,), 'how long it took')

    def test_retry_sends_the_last_message_again(self):
        self.turn('FLAKY')
        self.assertEqual(self.kinds(), ['user', 'error'])
        self.assertTrue(self.controller.retry())
        self.assertTrue(run_until(lambda: not self.controller.busy))
        self.assertEqual(self.kinds(), ['user', 'error', 'assistant'], 'no second user message')
        self.assertEqual(self.controller.conversation.items[-1]['text'], 'recovered')

    def test_retry_needs_a_message(self):
        self.assertFalse(self.controller.retry())

    def test_text_file_goes_inside_the_message(self):
        note = self.fake.dir / 'nota.txt'
        note.write_text('contenido de la nota')
        self.turn('resumilo', [(str(note), 'nota.txt')])
        user, reply = self.controller.conversation.items
        self.assertEqual(user['files'], [{'path': str(note), 'name': 'nota.txt'}])
        self.assertIn('contenido de la nota', reply['text'])

    def test_other_files_go_as_a_path(self):
        data = self.fake.dir / 'datos.bin'
        data.write_bytes(b'\0\1\2')
        self.turn('miralo', [(str(data), 'datos.bin')])
        self.assertIn(f'[Archivo adjunto: {data}', self.controller.conversation.items[-1]['text'])

    def test_tool_images_are_saved(self):
        self.turn('PICTURE')
        tool = next(i for i in self.controller.conversation.items if i['kind'] == 'tool')
        [name] = tool['images']
        self.assertTrue((self.controller.conversation.media_dir / name).exists())
        self.assertEqual(self.view.named('finish_tool')[-1][3],
                         [self.controller.conversation.media_dir / name])

    def test_model_change_restarts_in_the_same_conversation(self):
        self.turn('hola')
        self.assertTrue(self.controller.set_model('haiku'))
        self.turn('chau')
        argv = self.fake.last_argv()
        self.assertEqual(argv[argv.index('--model') + 1], 'haiku')
        self.assertEqual(argv[argv.index('--resume') + 1], self.controller.conversation.session_id)


class CodexControllerTest(ControllerCase):
    """With ChatGPT (the fake codex app-server)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(self.controller.set_provider('codex'))

    def test_new_conversations_use_the_chosen_agent(self):
        self.assertEqual(self.controller.conversation.provider, 'codex')
        self.assertEqual(self.controller.config['provider'], 'codex')
        self.assertEqual(self.view.named('show_provider')[-1][0].name, 'ChatGPT')

    def test_reply_is_shown_and_saved(self):
        self.turn('hello')
        conv = self.controller.conversation
        self.assertEqual(self.kinds(), ['user', 'assistant'])
        self.assertEqual(conv.items[1]['text'], 'echo (0 images): hello')
        self.assertEqual(''.join(c[0] for c in self.view.named('append_reply')), 'echo (0 images): hello')
        self.assertTrue(conv.session_id, 'the thread id was not stored')
        self.assertEqual(self.view.named('notify')[-1], ('ChatGPT respondió', 'echo (0 images): hello'))
        [thread] = self.fake.codex_requests('thread/start')
        self.assertEqual((thread['sandbox'], thread['approvalPolicy']), ('read-only', 'on-request'))
        self.assertIn('GNOME AI Lens', thread['developerInstructions'])
        reopened = self.history.load_all()[0]
        self.assertEqual((reopened.provider, reopened.session_id), ('codex', conv.session_id))

    def test_capture_goes_as_an_image(self):
        shot = self.fake.dir / 'shot.png'
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 40, 30)
        pixbuf.fill(0xffffffff)
        pixbuf.savev(str(shot), 'png', [], [])
        self.turn('', [(str(shot), 'Firefox')])
        self.assertIn('echo (1 images): [Captura de pantalla de «Firefox»]',
                      self.controller.conversation.items[-1]['text'])

    def ask(self):
        self.controller.send('PERMISSION')
        self.assertTrue(run_until(lambda: self.view.named('ask_permission')))
        return self.view.named('ask_permission')[0]

    def test_permission_allowed(self):
        request_id, request = self.ask()
        self.assertEqual((request['tool_name'], request['input']), ('Bash', {'command': 'touch /tmp/x'}))
        self.assertEqual(request['assistant'], 'ChatGPT')
        self.assertEqual(self.view.named('notify')[-1][0], 'ChatGPT necesita permiso')
        self.controller.answer_permission(request_id, True)
        self.assertTrue(run_until(lambda: not self.controller.busy))
        items = self.controller.conversation.items
        self.assertEqual(self.kinds(), ['user', 'tool', 'permission', 'assistant'])
        self.assertEqual(items[1]['output'], 'hecho')
        self.assertEqual(items[2]['verdict'], 'Permitido')
        self.assertEqual(items[2]['request']['assistant'], 'ChatGPT')
        self.assertEqual(items[3]['text'], 'allowed (accept)')

    def test_permission_always_lasts_for_the_session(self):
        request_id, request = self.ask()
        self.controller.answer_permission(request_id, True, request['permission_suggestions'])
        self.assertTrue(run_until(lambda: not self.controller.busy))
        self.assertEqual(self.controller.conversation.items[-1]['text'], 'allowed (acceptForSession)')

    def test_permission_denied(self):
        request_id, _request = self.ask()
        self.controller.answer_permission(request_id, False)
        self.assertTrue(run_until(lambda: not self.controller.busy))
        items = self.controller.conversation.items
        self.assertEqual(items[1]['output'], 'Denegado.')
        self.assertTrue(items[1]['error'])
        self.assertEqual(items[-1]['text'], 'denied')

    def test_interrupt(self):
        self.controller.send('SLOW')
        self.assertTrue(run_until(lambda: self.fake.codex_requests('turn/start')))
        self.controller.interrupt()
        self.assertTrue(run_until(lambda: not self.controller.busy))
        self.assertEqual(self.kinds(), ['user', 'note'])
        self.assertEqual(self.controller.conversation.items[-1]['text'], 'Detenido.')
        [interrupt] = self.fake.codex_requests('turn/interrupt')
        self.assertEqual(interrupt['threadId'], self.controller.conversation.session_id)

    def test_reopen_resumes_the_thread(self):
        self.turn('first')
        first = self.controller.conversation
        self.controller.new_conversation()
        self.turn('another')
        self.controller.open_conversation(first)
        self.turn('HISTORY')
        self.assertEqual(self.fake.codex_requests('thread/resume')[-1]['threadId'], first.session_id)
        self.assertEqual(first.items[-1]['text'], 'history: first')

    def test_lost_thread_continues_with_transcript(self):
        self.turn('first')
        conv = self.controller.conversation
        conv.session_id = MISSING_SESSION
        self.controller.new_conversation()
        self.controller.open_conversation(conv)
        self.turn('second')
        self.assertEqual(self.kinds(), ['user', 'assistant', 'user', 'note', 'assistant'])
        self.assertIn('Codex', conv.items[3]['text'])
        reply = conv.items[-1]['text']
        self.assertIn('ChatGPT: echo (0 images): first', reply)
        self.assertIn('second', reply)
        self.assertNotIn(conv.session_id, (None, MISSING_SESSION))

    def test_missing_binary_is_reported(self):
        os.environ['GNOME_AI_LENS_CODEX'] = str(Path(tempfile.gettempdir()) / 'missing-codex')
        self.controller.new_conversation()
        self.assertTrue(self.controller.send('hello'))
        self.assertFalse(self.controller.busy)
        self.assertIn('No se pudo iniciar Codex', self.controller.conversation.items[-1]['text'])

    def test_limits_are_shown_when_codex_starts(self):
        self.controller.prestart()
        self.assertTrue(run_until(lambda: self.last('show_limits') not in ('never called', [])))
        five_hour, week = self.last('show_limits')
        self.assertEqual((five_hour.window, five_hour.utilization), ('five_hour', 0.1))
        self.assertEqual((week.window, week.utilization), ('seven_day', 0.3))
        self.assertEqual(self.fake.codex_requests('thread/start'), [],
                         'starting ahead of time must not open a thread')

    def test_context_after_each_reply(self):
        self.turn('hello')
        self.assertTrue(run_until(lambda: self.last('show_context') == ContextUsage(21_000, 258_400)),
                        f"context: {self.view.named('show_context')}")

    def test_effort_is_the_threads_default_until_chosen(self):
        self.turn('hello')
        self.assertTrue(run_until(lambda: self.last('show_effort') == 'medium'))
        self.assertNotIn('effort', self.fake.codex_requests('turn/start')[-1])
        self.controller.set_effort('xhigh')
        self.assertEqual(self.controller.config['codex_effort'], 'xhigh')
        self.assertIsNone(self.controller.config['effort'], 'changed the Claude effort')
        self.assertTrue(run_until(lambda: self.last('show_effort') == 'xhigh'))
        self.turn('again')
        self.assertEqual(self.fake.codex_requests('turn/start')[-1]['effort'], 'xhigh')

    def test_each_conversation_keeps_its_agent(self):
        self.turn('to chatgpt')
        chatgpt = self.controller.conversation
        self.assertTrue(self.controller.set_provider('claude'))
        self.assertIsNot(self.controller.conversation, chatgpt, 'no new conversation')
        self.assertEqual(self.controller.conversation.provider, 'claude')
        self.turn('to claude')
        self.assertEqual(self.controller.conversation.items[-1]['text'], 'echo (0 images): to claude')
        self.assertEqual(len(self.fake.codex_requests('turn/start')), 1)
        self.controller.open_conversation(chatgpt)
        self.assertEqual(self.view.named('show_provider')[-1][0].id, 'codex')
        self.assertEqual(self.controller.config['provider'], 'claude', 'reopening changed the default')
        self.turn('HISTORY')
        self.assertEqual(chatgpt.items[-1]['text'], 'history: to chatgpt')

    def test_switching_agent_while_busy_is_refused(self):
        self.controller.send('SLOW')
        self.assertFalse(self.controller.set_provider('claude'))
        self.controller.interrupt()
        self.assertTrue(run_until(lambda: not self.controller.busy))

    def test_reasoning_and_plan(self):
        self.turn('THINK')
        thinking = dict(self.controller.conversation.items[1])
        self.assertIsInstance(thinking.pop('time'), int)
        self.assertIsInstance(thinking.pop('seconds'), int)
        self.assertEqual(thinking, {'kind': 'thinking', 'text': '**Looking** at it carefully.'})
        reply = self.controller.conversation.items[-1]
        self.assertEqual(reply['kind'], 'assistant')
        self.assertEqual(reply['model'], 'ChatGPT')  # the default model: the agent's name
        self.assertGreaterEqual(reply['seconds'], 0)
        [meta] = self.view.named('end_reply')[-1:]
        self.assertEqual(meta[0]['model'], 'ChatGPT')
        self.assertEqual(self.controller.model_name(), 'ChatGPT')
        self.turn('PLAN')
        plan = [i for i in self.controller.conversation.items if i['kind'] == 'tool'][-1]
        self.assertEqual(plan['name'], 'TodoWrite')
        self.assertEqual([t['status'] for t in plan['input']['todos']], ['completed', 'in_progress'])

    def test_models_are_reported(self):
        self.controller.prestart()
        self.assertTrue(run_until(lambda: self.view.named('show_models')))
        provider, models = self.view.named('show_models')[-1]
        self.assertEqual(provider.id, 'codex')
        self.assertEqual(models, [('gpt-fast', 'GPT Fast'), ('gpt-deep', 'GPT Deep')])
        self.controller.set_model('gpt-deep')
        self.assertEqual(self.controller.model_name(), 'GPT Deep', 'replies name the model')

    def test_limits_are_kept_per_agent(self):
        self.turn('hello')
        self.assertEqual(self.controller.limits[0].utilization, 0.11)
        self.controller.set_provider('claude')
        self.assertEqual(self.last('show_limits'), [])
        self.turn('hello')
        self.assertEqual(self.controller.limits[0].utilization, 0.5)
        self.controller.set_provider('codex')
        self.assertEqual(self.last('show_limits')[0].utilization, 0.11)


if __name__ == '__main__':
    unittest.main()
