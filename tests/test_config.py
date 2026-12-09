"""config.json: defaults, broken file and atomic saving."""

import json
import tempfile
import unittest
from pathlib import Path

from gnome_ai_lens.config import DEFAULT_CONFIG, load_config, save_config


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / 'sub' / 'config.json'

    def tearDown(self):
        self._tmp.cleanup()

    def test_creates_defaults(self):
        self.assertEqual(load_config(self.path), DEFAULT_CONFIG)
        self.assertEqual(json.loads(self.path.read_text()), DEFAULT_CONFIG)

    def test_user_values_over_defaults(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"model": "haiku"}')
        config = load_config(self.path)
        self.assertEqual(config['model'], 'haiku')
        self.assertEqual(config['workdir'], DEFAULT_CONFIG['workdir'])

    def test_broken_file_falls_back_to_defaults(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{roto')
        with self.assertLogs('gnome_ai_lens.config', 'WARNING'):
            self.assertEqual(load_config(self.path), DEFAULT_CONFIG)

    def test_save_keeps_only_known_keys(self):
        save_config(dict(DEFAULT_CONFIG, model='opus', extra=1), self.path)
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved['model'], 'opus')
        self.assertNotIn('extra', saved)


if __name__ == '__main__':
    unittest.main()
