"""Attachments: read and downscale captures, and describe other files for the agent."""

from pathlib import Path

from gi.repository import GdkPixbuf, Gio

INLINE_LIMIT = 200 * 1024  # text files up to this size go inside the message


def is_image(path):
    """Is it an image (by its name and contents)?"""
    content_type, _uncertain = Gio.content_type_guess(str(path), None)
    return Gio.content_type_is_a(content_type, 'image/*')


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


def read_text(path):
    """The file's text if it is a small text file, otherwise None."""
    path = Path(path)
    try:
        if path.stat().st_size > INLINE_LIMIT:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b'\0' in data[:8192]:
        return None
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def file_block(path):
    """What the agent receives for an attached file: the text of a small text file, or
    its path so it reads it with its own tools (PDF, large or binary files)."""
    text = read_text(path)
    if text is None:
        return (f'[Archivo adjunto: {path} — leelo con tus herramientas si hace falta para '
                'responder]')
    fence = '````' if '```' in text else '```'
    return f'[Archivo adjunto: {path}]\n{fence}\n{text}\n{fence}'
