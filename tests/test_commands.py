"""Slash commands in the composer."""

import unittest

from gnome_ai_lens.ui.commands import COMMANDS, fold, match_commands, slash_query


def names(query):
    return [command.name for command in match_commands(query)]


class CommandsTest(unittest.TestCase):
    def test_query(self):
        self.assertEqual(slash_query('/'), '')
        self.assertEqual(slash_query('/Tradu'), 'tradu')
        self.assertEqual(slash_query('/búsc'), 'busc')
        self.assertIsNone(slash_query('hola'))
        self.assertIsNone(slash_query('/traducir esto'))  # already writing the message
        self.assertIsNone(slash_query(' /x'))

    def test_names(self):
        self.assertEqual([command.name for command in COMMANDS[:4]],
                         ['explicar', 'traducir', 'extraer', 'resolver'])
        self.assertEqual(len({command.name for command in COMMANDS}), len(COMMANDS))
        for command in COMMANDS:
            self.assertTrue(bool(command.prompt) != bool(command.action), command)

    def test_match(self):
        self.assertEqual(len(match_commands('')), len(COMMANDS))
        self.assertEqual(names('tra')[0], 'traducir')
        self.assertIn('extraer', names('tra'))  # contains it
        self.assertEqual(names('ex')[:3], ['explicar', 'extraer', 'exportar'])
        self.assertEqual(names('conversacion'), ['nueva'])  # by its title, without accents
        self.assertEqual(names('zzz'), [])

    def test_fold(self):
        self.assertEqual(fold('Conversación NUEVA'), 'conversacion nueva')


if __name__ == '__main__':
    unittest.main()
