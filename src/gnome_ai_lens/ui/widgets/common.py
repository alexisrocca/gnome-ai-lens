"""Shared message pieces: markup labels, code blocks and thumbnails."""

import os
import re

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango


def copy_to_clipboard(widget, text):
    widget.get_display().get_clipboard().set(text)


def open_file(widget, path):
    Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(widget.get_root(), None, None)


def set_markup(label, markup):
    """Set Pango markup on a label; invalid markup is shown as plain text."""
    try:
        # Pango does not know <a>: Gtk.Label handles it.
        Pango.parse_markup(re.sub(r'</?a\b[^>]*>', '', markup), -1, '\u0000')
        label.set_markup(markup)
    except GLib.Error:
        label.set_text(markup)


def markup_label(markup, css=None):
    """Selectable label with Pango markup; invalid markup is shown as plain text."""
    label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                      selectable=True, focusable=False)
    set_markup(label, markup)
    if css:
        label.add_css_class(css)
    return label


def code_block(text):
    label = Gtk.Label(label=text, xalign=0, yalign=0, selectable=True, focusable=False,
                      css_classes=['monospace'])
    scroller = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                  hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                  propagate_natural_height=True, child=label)
    copy = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copiar',
                      halign=Gtk.Align.END, valign=Gtk.Align.START,
                      css_classes=['flat', 'circular'])
    copy.connect('clicked', lambda b: copy_to_clipboard(b, text))
    overlay = Gtk.Overlay(child=scroller, css_classes=['code-block'])
    overlay.add_overlay(copy)
    return overlay


def thumbnail(path, width, height):
    """Thumbnail that fits in width×height (Gtk.Picture would request the real size)."""
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, True)
        picture = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
        picture.set_size_request(pixbuf.get_width(), pixbuf.get_height())
    except GLib.Error:
        picture = Gtk.Picture(alternative_text=os.path.basename(str(path)))
        picture.set_size_request(width, height)
    picture.set_content_fit(Gtk.ContentFit.SCALE_DOWN)  # never upscale
    picture.set_halign(Gtk.Align.START)
    picture.set_valign(Gtk.Align.START)
    picture.add_css_class('thumb')
    return picture
