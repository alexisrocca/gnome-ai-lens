"""Parsing of what Claude Code reports about context, usage limits and effort."""

import unittest

from gnome_ai_lens.claude.usage import (
    ContextUsage,
    UsageLimit,
    applied_effort,
    parse_context,
    parse_limits,
)

# As sent by Claude Code 2.1 (trimmed).
RATE_LIMIT_EVENT = {'type': 'rate_limit_event', 'rate_limit_info': {
    'status': 'allowed', 'resetsAt': 1796869800, 'rateLimitType': 'five_hour',
    'overageStatus': 'rejected', 'isUsingOverage': False,
    'unifiedWindows': {
        'seven_day': {'utilization': 0.23, 'resetsAt': 1797174000, 'status': 'allowed'},
        'five_hour': {'utilization': 0.53, 'resetsAt': 1796869800, 'status': 'allowed'}}}}


class ContextTest(unittest.TestCase):
    def test_from_get_context_usage(self):
        usage = parse_context({'totalTokens': 37317, 'maxTokens': 400000, 'percentage': 9})
        self.assertEqual(usage, ContextUsage(37317, 400000))
        self.assertAlmostEqual(usage.fraction, 0.0933, places=3)

    def test_fraction_never_exceeds_one(self):
        self.assertEqual(ContextUsage(500, 400).fraction, 1.0)

    def test_missing_or_invalid(self):
        for response in (None, {}, {'totalTokens': 10}, {'totalTokens': 10, 'maxTokens': 0},
                         {'totalTokens': '10', 'maxTokens': 100}):
            self.assertIsNone(parse_context(response), response)


class LimitsTest(unittest.TestCase):
    def test_every_window_session_first(self):
        self.assertEqual(parse_limits(RATE_LIMIT_EVENT), [
            UsageLimit('five_hour', 0.53, 1796869800.0, 'allowed'),
            UsageLimit('seven_day', 0.23, 1797174000.0, 'allowed')])

    def test_other_windows_go_last(self):
        event = {'rate_limit_info': {'unifiedWindows': {
            'seven_day_opus': {'utilization': 0.9}, 'five_hour': {'utilization': 0.1}}}}
        self.assertEqual([limit.window for limit in parse_limits(event)], ['five_hour', 'seven_day_opus'])

    def test_older_versions_report_a_single_window(self):
        event = {'rate_limit_info': {'status': 'allowed_warning', 'rateLimitType': 'seven_day',
                                     'utilization': 0.81, 'resetsAt': 100}}
        self.assertEqual(parse_limits(event), [UsageLimit('seven_day', 0.81, 100.0, 'allowed_warning')])

    def test_unknown_or_out_of_range_values(self):
        event = {'rate_limit_info': {'unifiedWindows': {
            'five_hour': {'utilization': 1.7, 'resetsAt': 'soon'},
            'seven_day': {'utilization': None}}}}
        five, seven = parse_limits(event)
        self.assertEqual((five.utilization, five.resets_at), (1.0, None))
        self.assertIsNone(seven.utilization)

    def test_empty(self):
        self.assertEqual(parse_limits({}), [])
        self.assertEqual(parse_limits({'rate_limit_info': {'status': 'allowed'}}), [])

    def test_window_starts_over_after_its_reset(self):
        limit = UsageLimit('five_hour', 0.8, 1000.0, 'allowed_warning')
        self.assertIs(limit.current(999), limit)
        self.assertEqual(limit.current(1000), UsageLimit('five_hour', 0.0, None, 'allowed'))


class EffortTest(unittest.TestCase):
    def test_applied_effort(self):
        self.assertEqual(applied_effort({'effective': {}, 'applied': {'effort': 'medium'}}), 'medium')
        self.assertIsNone(applied_effort({'applied': {}}))
        self.assertIsNone(applied_effort(None))


if __name__ == '__main__':
    unittest.main()
