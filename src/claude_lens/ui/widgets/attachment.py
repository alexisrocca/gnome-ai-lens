"""Attached capture in the composer, not sent yet."""

import os

from gi.repository import Gtk, Pango

from .common import thumbnail


class Attachment(Gtk.Box):
    """Attached capture, not sent yet: thumbnail, its source and a button to remove it."""

    def __init__(self, path, source, on_remove):
        super().__init__(spacing=8, css_classes=['attachment'])
        self.path, self.source = path, source
        self.append(thumbnail(path, 72, 48))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        texts.append(Gtk.Label(label='Captura', xalign=0, css_classes=['caption-heading']))
        texts.append(Gtk.Label(label=source or os.path.basename(path), xalign=0,
                               ellipsize=Pango.EllipsizeMode.END, max_width_chars=22,
                               css_classes=['caption', 'dim-label']))
        self.append(texts)
        remove = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Quitar',
                            valign=Gtk.Align.CENTER, css_classes=['flat', 'circular'])
        remove.connect('clicked', lambda b: on_remove(self))
        self.append(remove)
