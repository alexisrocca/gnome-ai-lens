"""Captures: read and downscale them before sending."""

from gi.repository import GdkPixbuf


def image_png(path, max_side):
    """The image as PNG, downscaled if any side exceeds max_side pixels."""
    pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path))
    width, height = pixbuf.get_width(), pixbuf.get_height()
    if max(width, height) > max_side:
        scale = max_side / max(width, height)
        pixbuf = pixbuf.scale_simple(max(1, int(width * scale)), max(1, int(height * scale)),
                                     GdkPixbuf.InterpType.BILINEAR)
    _ok, data = pixbuf.save_to_bufferv('png', [], [])
    return data
