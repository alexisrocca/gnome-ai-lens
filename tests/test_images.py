"""Captures: downscaled before sending."""

import tempfile
import unittest
from pathlib import Path

from gnome_ai_lens.desktop.images import image_png

from gi.repository import GdkPixbuf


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


if __name__ == '__main__':
    unittest.main()
