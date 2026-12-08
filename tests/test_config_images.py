import base64
import json
import os
import tempfile
import unittest
from pathlib import Path

from gi.repository import GdkPixbuf

from claude_lens.config import DEFAULT_CONFIG, claude_bin, load_config, save_config
from claude_lens.images import image_block, image_png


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
        with self.assertLogs('claude_lens.config', 'WARNING'):
            self.assertEqual(load_config(self.path), DEFAULT_CONFIG)

    def test_save_keeps_only_known_keys(self):
        save_config(dict(DEFAULT_CONFIG, model='opus', extra=1), self.path)
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved['model'], 'opus')
        self.assertNotIn('extra', saved)

    def test_claude_bin_override(self):
        old = os.environ.get('CLAUDE_LENS_CLAUDE')
        os.environ['CLAUDE_LENS_CLAUDE'] = '/x/claude'
        try:
            self.assertEqual(claude_bin(), '/x/claude')
        finally:
            if old is None:
                del os.environ['CLAUDE_LENS_CLAUDE']
            else:
                os.environ['CLAUDE_LENS_CLAUDE'] = old


class ImagesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / 'shot.png'
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 3000, 1000)
        pixbuf.fill(0x3465a4ff)
        pixbuf.savev(str(self.path), 'png', [], [])

    def tearDown(self):
        self._tmp.cleanup()

    def size(self, png):
        loader = GdkPixbuf.PixbufLoader.new_with_type('png')
        loader.write(png)
        loader.close()
        pixbuf = loader.get_pixbuf()
        return pixbuf.get_width(), pixbuf.get_height()

    def test_downscales_long_side(self):
        self.assertEqual(self.size(image_png(self.path, 1500)), (1500, 500))

    def test_small_images_untouched(self):
        self.assertEqual(self.size(image_png(self.path, 4000)), (3000, 1000))

    def test_block(self):
        block = image_block(b'png')
        self.assertEqual(block['source']['media_type'], 'image/png')
        self.assertEqual(base64.b64decode(block['source']['data']), b'png')


if __name__ == '__main__':
    unittest.main()
