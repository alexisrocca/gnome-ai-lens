"""How Claude Code is invoked and its message format (pure functions)."""

import base64
import os
import unittest
from unittest import mock

from gnome_ai_lens.claude import protocol
from gnome_ai_lens.claude.command import build_argv, claude_bin
from gnome_ai_lens.config import DEFAULT_CONFIG


class CommandTest(unittest.TestCase):
    def test_claude_bin_override(self):
        with mock.patch.dict(os.environ, {'GNOME_AI_LENS_CLAUDE': '/x/claude'}):
            self.assertEqual(claude_bin(), '/x/claude')

    def test_argv_always_asks_permission_through_stdio(self):
        argv = build_argv(dict(DEFAULT_CONFIG, auto_allow=['Read', 'Bash']), '/tmp')
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'default')
        self.assertEqual(argv[argv.index('--permission-prompt-tool') + 1], 'stdio')
        self.assertEqual(argv[argv.index('--allowedTools') + 1], 'Read,Bash')
        self.assertIn('/tmp', argv[argv.index('--append-system-prompt') + 1])

    def test_argv_effort(self):
        self.assertNotIn('--effort', build_argv(DEFAULT_CONFIG, '/tmp'))
        argv = build_argv(dict(DEFAULT_CONFIG, effort='xhigh'), '/tmp')
        self.assertEqual(argv[argv.index('--effort') + 1], 'xhigh')

    def test_settings_requests(self):
        self.assertEqual(protocol.effort_request('low'),
                         {'subtype': 'apply_flag_settings', 'settings': {'effortLevel': 'low'}})
        self.assertEqual(protocol.effort_request(None)['settings'], {'effortLevel': None})
        self.assertEqual(protocol.context_usage_request()['subtype'], 'get_context_usage')
        self.assertEqual(protocol.settings_request(), {'subtype': 'get_settings'})

    def test_argv_options(self):
        argv = build_argv(dict(DEFAULT_CONFIG, model='haiku', mcp=False), '/tmp', 'abc')
        self.assertEqual(argv[argv.index('--model') + 1], 'haiku')
        self.assertEqual(argv[argv.index('--resume') + 1], 'abc')
        self.assertIn('--strict-mcp-config', argv)
        argv = build_argv(dict(DEFAULT_CONFIG, mcp=True, auto_allow=[]), '/tmp')
        self.assertNotIn('--strict-mcp-config', argv)
        self.assertNotIn('--resume', argv)
        self.assertNotIn('--allowedTools', argv)


class ProtocolTest(unittest.TestCase):
    def test_image_block(self):
        block = protocol.image_block(b'png')
        self.assertEqual(block['source']['media_type'], 'image/png')
        self.assertEqual(base64.b64decode(block['source']['data']), b'png')

    def test_user_message(self):
        message = protocol.user_message([protocol.text_block('hello')], None)
        self.assertEqual(message['message'], {'role': 'user', 'content': [{'type': 'text', 'text': 'hello'}]})
        self.assertEqual(message['session_id'], '')

    def test_allow_rules_only_for_this_session(self):
        rules = [{'type': 'addRules', 'destination': 'localSettings', 'rules': []}]
        response = protocol.permission_response('r1', True, {'command': 'ls'}, rules)['response']
        self.assertEqual(response['request_id'], 'r1')
        allow = response['response']
        self.assertEqual(allow['behavior'], 'allow')
        self.assertEqual(allow['updatedInput'], {'command': 'ls'})
        self.assertEqual([r['destination'] for r in allow['updatedPermissions']], ['session'])
        self.assertEqual(rules[0]['destination'], 'localSettings', 'the suggested rules must not be modified')

    def test_deny(self):
        deny = protocol.permission_response('r1', False, {})['response']['response']
        self.assertEqual(deny, {'behavior': 'deny', 'message': protocol.DENIED_MESSAGE})

    def test_results(self):
        self.assertFalse(protocol.result_failed({'subtype': 'success', 'is_error': False}))
        failed = {'subtype': 'error_during_execution', 'is_error': True, 'errors': ['a', 'b']}
        self.assertTrue(protocol.result_failed(failed))
        self.assertEqual(protocol.result_detail(failed), 'a, b')
        self.assertTrue(protocol.is_missing_session('No conversation found with session ID: x'))
        self.assertFalse(protocol.is_missing_session(None))


if __name__ == '__main__':
    unittest.main()
