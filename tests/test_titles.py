"""Short conversation titles (conversation/titles.py): what is asked and what is kept."""

import unittest

from gnome_ai_lens.conversation.titles import MAX_LENGTH, claude_argv, clean_title, title_prompt


class CleanTitleTest(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(clean_title('Plan de estudio para el final\n'), 'Plan de estudio para el final')

    def test_quotes_label_markdown_and_period(self):
        for answer in ('"Plan de estudio"', '«Plan de estudio».', 'Título: Plan de estudio',
                       '**Plan de estudio**', '# Plan de estudio', '\n\n  Plan de estudio  \nOtra'):
            self.assertEqual(clean_title(answer), 'Plan de estudio', answer)

    def test_nothing(self):
        self.assertEqual(clean_title(''), '')
        self.assertEqual(clean_title('  \n "" '), '')

    def test_long_is_cut_at_a_word(self):
        title = clean_title('palabra ' * 20)
        self.assertLessEqual(len(title), MAX_LENGTH + 1)
        self.assertTrue(title.endswith('palabra…'), title)


class PromptTest(unittest.TestCase):
    def test_has_the_message_and_the_reply(self):
        prompt = title_prompt('  ¿qué es esto?  ', 'Es un gráfico de barras.')
        self.assertIn('<mensaje>\n¿qué es esto?\n</mensaje>', prompt)
        self.assertIn('Es un gráfico de barras.', prompt)

    def test_a_capture_without_text(self):
        self.assertIn('(una captura de pantalla)', title_prompt('', 'Es un gráfico.'))

    def test_claude_runs_without_tools_nor_saving(self):
        argv = claude_argv()
        self.assertEqual(argv[argv.index('--tools') + 1], '')
        self.assertIn('--no-session-persistence', argv)
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'default')


if __name__ == '__main__':
    unittest.main()
