"""Attached capture in the composer, not sent yet."""

import os

from gi.repository import Gio, Gtk, Pango

from .common import thumbnail


def _is_image(path):
    content_type, _uncertain = Gio.content_type_guess(str(path), None)
    return Gio.content_type_is_a(content_type, 'image/*')


class Attachment(Gtk.Box):
    """Attached capture or file, not sent yet: thumbnail (or file icon), its source and a
    button to remove it."""

    def __init__(self, path, source, on_remove):
        super().__init__(spacing=8, css_classes=['attachment'])
        self.path, self.source = path, source
        self.image = _is_image(path)
        if self.image:
            # A click shows it bigger.
            preview = Gtk.Popover(child=thumbnail(path, 420, 300))
            button = Gtk.MenuButton(child=thumbnail(path, 72, 48), popover=preview,
                                    tooltip_text='Ver más grande',
                                    css_classes=['flat', 'attachment-thumb'])
            self.append(button)
        else:
            self.append(Gtk.Image(icon_name='edit-paste-symbolic' if source.startswith('Texto pegado')
                                  else 'text-x-generic-symbolic', pixel_size=32,
                                  margin_start=8, margin_end=4, css_classes=['dim-label']))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        pasted = source.startswith('Texto pegado')
        title = 'Captura' if self.image else 'Texto' if pasted else 'Archivo'
        texts.append(Gtk.Label(label=title, xalign=0, css_classes=['caption-heading']))
        texts.append(Gtk.Label(label=source or os.path.basename(path), xalign=0,
                               ellipsize=Pango.EllipsizeMode.END, max_width_chars=22,
                               css_classes=['caption', 'dim-label']))
        self.append(texts)
        remove = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Quitar',
                            valign=Gtk.Align.CENTER, css_classes=['flat', 'circular'])
        remove.connect('clicked', lambda b: on_remove(self))
        self.append(remove)
