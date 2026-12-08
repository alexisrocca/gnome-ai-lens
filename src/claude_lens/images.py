"""Capturas: achicarlas y convertirlas en bloques de imagen para Claude."""

import base64

from gi.repository import GdkPixbuf


def image_png(path, max_side):
    """La imagen como PNG, achicada si algún lado pasa de max_side píxeles."""
    pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path))
    width, height = pixbuf.get_width(), pixbuf.get_height()
    if max(width, height) > max_side:
        scale = max_side / max(width, height)
        pixbuf = pixbuf.scale_simple(max(1, int(width * scale)), max(1, int(height * scale)),
                                     GdkPixbuf.InterpType.BILINEAR)
    _ok, data = pixbuf.save_to_bufferv('png', [], [])
    return data


def image_block(png):
    return {'type': 'image',
            'source': {'type': 'base64', 'media_type': 'image/png',
                       'data': base64.b64encode(png).decode()}}
