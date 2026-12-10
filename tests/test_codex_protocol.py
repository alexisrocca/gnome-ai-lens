"""Codex app-server messages and their translation into Claude Code events."""

import unittest

from gnome_ai_lens.claude import protocol as claude
from gnome_ai_lens.claude.usage import parse_context, parse_limits
from gnome_ai_lens.codex import protocol


class InputTest(unittest.TestCase):
    def test_text_and_png_become_codex_input(self):
        content = [claude.text_block('hola'), claude.image_block(b'png')]
        self.assertEqual(protocol.user_input(content), [
            {'type': 'text', 'text': 'hola'},
            {'type': 'image', 'url': 'data:image/png;base64,cG5n'}])

    def test_thread_is_read_only_and_asks_for_the_rest(self):
        params = protocol.thread_params({'codex_model': None}, '/home/u', 'be brief')
        self.assertEqual((params['sandbox'], params['approvalPolicy']), ('read-only', 'on-request'))
        self.assertEqual(params['developerInstructions'], 'be brief')
        self.assertNotIn('model', params)
        self.assertEqual(protocol.thread_params({'codex_model': 'gpt-x'}, '/', '')['model'], 'gpt-x')

    def test_decisions(self):
        self.assertEqual(protocol.decision(True, None), {'decision': 'accept'})
        self.assertEqual(protocol.decision(True, [{'type': 'session'}]),
                         {'decision': 'acceptForSession'})
        self.assertEqual(protocol.decision(False, [{'type': 'session'}]), {'decision': 'decline'})


class ItemsTest(unittest.TestCase):
    def test_command_without_the_shell_wrapper(self):
        self.assertEqual(protocol.command_text({'command': "/usr/bin/bash -lc 'ls -la'"}), 'ls -la')
        self.assertEqual(protocol.command_text({'command': 'x', 'commandActions': [
            {'type': 'read', 'command': 'cat a.txt'}]}), 'cat a.txt')
        self.assertEqual(protocol.command_text({'command': 'git status'}), 'git status')

    def test_command_execution_is_a_bash_tool(self):
        started = {'type': 'commandExecution', 'id': 'e1', 'command': "bash -lc 'false'",
                   'status': 'inProgress'}
        [use] = protocol.tool_events(started, started=True)
        self.assertEqual(use['message']['content'][0],
                         {'type': 'tool_use', 'id': 'e1', 'name': 'Bash', 'input': {'command': 'false'}})
        [done] = protocol.tool_events(dict(started, status='failed', exitCode=1,
                                           aggregatedOutput='boom'), started=False)
        self.assertEqual(done['message']['content'][0],
                         {'type': 'tool_result', 'tool_use_id': 'e1', 'content': 'boom', 'is_error': True})

    def test_declined_command(self):
        output = protocol.tool_output({'type': 'commandExecution', 'status': 'declined'})
        self.assertEqual(output, ('Denegado.', True))

    def test_file_change_is_an_edit_with_its_diff(self):
        item = {'type': 'fileChange', 'id': 'f1', 'status': 'inProgress', 'changes': [
            {'path': '/tmp/a', 'kind': {'type': 'add'}, 'diff': '+hola'}]}
        self.assertEqual(protocol.tool_use(item), ('Edit', {'file_path': '/tmp/a', 'diff': '+hola'}))

    def test_web_search_and_messages(self):
        self.assertEqual(protocol.tool_use({'type': 'webSearch', 'id': 'w', 'query': 'gnome'}),
                         ('WebSearch', {'query': 'gnome'}))
        self.assertEqual(protocol.tool_use({'type': 'webSearch', 'id': 'w', 'query': '',
                                            'action': {'type': 'openPage', 'url': 'https://x'}}),
                         ('WebFetch', {'url': 'https://x'}))
        self.assertIsNone(protocol.tool_use({'type': 'agentMessage', 'id': 'm'}))
        self.assertIsNone(protocol.tool_use({'type': 'reasoning', 'id': 'r'}))

    def test_command_approval_as_permission_request(self):
        request = protocol.permission_request('item/commandExecution/requestApproval', {
            'itemId': 'e1', 'reason': '¿Crear el archivo?',
            'command': "/usr/bin/bash -lc 'touch /tmp/x'"}, None)
        self.assertEqual(request['subtype'], 'can_use_tool')
        self.assertEqual((request['tool_name'], request['input']), ('Bash', {'command': 'touch /tmp/x'}))
        self.assertEqual(request['description'], '¿Crear el archivo?')
        self.assertTrue(request['permission_suggestions'], 'no "always allow"')

    def test_file_approval_shows_the_item_changes(self):
        item = {'type': 'fileChange', 'changes': [{'path': '/a', 'diff': '-x\n+y'}]}
        request = protocol.permission_request('item/fileChange/requestApproval',
                                              {'itemId': 'f1'}, item)
        self.assertEqual(request['input'], {'file_path': '/a', 'diff': '-x\n+y'})


class UsageTest(unittest.TestCase):
    def test_context_from_the_last_request(self):
        usage = parse_context(protocol.context_usage({
            'last': {'totalTokens': 20311}, 'total': {'totalTokens': 60516},
            'modelContextWindow': 258400}))
        self.assertEqual((usage.used, usage.limit), (20311, 258400))
        self.assertIsNone(protocol.context_usage({'last': {}}))

    def test_rate_limits_as_claude_windows(self):
        """As reported by a ChatGPT Plus account (codex-cli 0.174)."""
        event = protocol.rate_limit_event({
            'limitId': 'codex', 'planType': 'plus', 'rateLimitReachedType': None,
            'primary': {'usedPercent': 2, 'windowDurationMins': 300, 'resetsAt': 1796879579},
            'secondary': {'usedPercent': 45, 'windowDurationMins': 10080, 'resetsAt': 1796900733}})
        five_hour, week = parse_limits(event)
        self.assertEqual((five_hour.window, five_hour.utilization, five_hour.resets_at),
                         ('five_hour', 0.02, 1796879579))
        self.assertEqual((week.window, week.utilization, week.status), ('seven_day', 0.45, 'allowed'))

    def test_reached_limit_is_rejected(self):
        event = protocol.rate_limit_event({'rateLimitReachedType': 'rateLimitReached', 'primary': {
            'usedPercent': 100, 'windowDurationMins': 300, 'resetsAt': 1}, 'secondary': None})
        [limit] = parse_limits(event)
        self.assertEqual(limit.status, 'rejected')


class ResultTest(unittest.TestCase):
    def test_completed_failed_and_interrupted_turns(self):
        self.assertFalse(claude.result_failed(protocol.turn_result({'status': 'completed'}, None)))
        failed = protocol.turn_result({'status': 'failed', 'error': {'message': 'quota'}}, None)
        self.assertEqual((claude.result_failed(failed), claude.result_detail(failed)), (True, 'quota'))
        failed = protocol.turn_result({'status': 'failed', 'error': None}, 'stream error')
        self.assertEqual(claude.result_detail(failed), 'stream error')
        self.assertTrue(claude.result_failed(protocol.turn_result({'status': 'interrupted'}, None)))

    def test_missing_thread(self):
        self.assertTrue(protocol.is_missing_thread('no rollout found for thread id 0000'))
        self.assertFalse(protocol.is_missing_thread('rate limited'))


if __name__ == '__main__':
    unittest.main()


class PlanAndModelsTest(unittest.TestCase):
    def test_plan_is_a_todo_list(self):
        events = protocol.plan_events({'plan': [{'step': 'A', 'status': 'completed'},
                                                {'step': 'B', 'status': 'inProgress'},
                                                {'step': 'C', 'status': 'pending'}]}, 'plan-1')
        use = events[0]['message']['content'][0]
        self.assertEqual((use['name'], use['id']), ('TodoWrite', 'plan-1'))
        self.assertEqual([t['status'] for t in use['input']['todos']],
                         ['completed', 'in_progress', 'pending'])
        self.assertEqual(events[1]['message']['content'][0]['tool_use_id'], 'plan-1')

    def test_empty_plan_shows_nothing(self):
        self.assertEqual(protocol.plan_events({'plan': []}, 'p'), [])

    def test_models_skip_hidden_ones(self):
        event = protocol.models_event({'data': [{'id': 'a', 'displayName': 'A'},
                                                {'id': 'b', 'displayName': 'B', 'hidden': True}]})
        self.assertEqual(event, {'type': 'system', 'subtype': 'models', 'models': [('a', 'A')]})
        self.assertIsNone(protocol.models_event(None))
