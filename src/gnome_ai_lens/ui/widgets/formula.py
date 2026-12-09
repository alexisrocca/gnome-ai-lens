"""Display LaTeX formulas: a sharp image at the screen scale, or text if impossible."""

import math

from gi.repository import Adw, Gdk, GLib, Graphene, Gtk

from ...rendering.latex_image import render_png
from ...rendering.latex_markup import split_lines, to_markup
from .common import copy_to_clipboard, markup_label


class MathImage(Gtk.Widget):
    """A PNG drawn at the screen scale: measures pixels / scale so it stays sharp."""

    def __init__(self, png, width, height, scale):
        super().__init__(halign=Gtk.Align.CENTER)
        self._texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(png))
        self._size = (math.ceil(width / scale), math.ceil(height / scale))

    def do_measure(self, orientation, _for_size):
        size = self._size[0 if orientation == Gtk.Orientation.HORIZONTAL else 1]
        return size, size, -1, -1

    def do_snapshot(self, snapshot):
        snapshot.append_texture(self._texture, Graphene.Rect().init(0, 0, *self._size))


class MathBlock(Gtk.Overlay):
    """Display LaTeX formula drawn in the text color; redrawn when the theme or the
    scale changes. Shown as text if it cannot be rendered."""

    def __init__(self, latex):
        super().__init__(css_classes=['math-block'], tooltip_text=latex)
        self.latex = latex
        self._lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                              halign=Gtk.Align.CENTER)
        self.set_child(Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                          hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                          propagate_natural_height=True, child=self._lines))
        copy = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copiar LaTeX',
                          halign=Gtk.Align.END, valign=Gtk.Align.START,
                          css_classes=['flat', 'circular', 'reveal'])
        copy.connect('clicked', lambda b: copy_to_clipboard(b, latex))
        self.add_overlay(copy)
        self._theme_handler = 0
        self.connect('realize', self._on_realize)
        self.connect('unrealize', self._on_unrealize)
        self.connect('notify::scale-factor', lambda *a: self.get_realized() and self._render())

    @property
    def rendered(self):
        """True if rendered as an image (False: as text)."""
        child = self._lines.get_first_child()
        return isinstance(child, MathImage)

    def _on_realize(self, _widget):
        style = Adw.StyleManager.get_default()
        # On idle: when the signal arrives, the theme colors have not been recomputed yet.
        self._theme_handler = style.connect('notify::dark', lambda *a: GLib.idle_add(self._render))
        self._render()

    def _on_unrealize(self, _widget):
        if self._theme_handler:
            Adw.StyleManager.get_default().disconnect(self._theme_handler)
            self._theme_handler = 0

    def _render(self):
        while child := self._lines.get_first_child():
            self._lines.remove(child)
        rgba = self.get_color()
        color = '#{:02x}{:02x}{:02x}'.format(*(round(c * 255) for c in (rgba.red, rgba.green, rgba.blue)))
        scale = self.get_scale_factor()
        images = []
        for line in split_lines(self.latex):
            rendered = render_png(line, color, scale)
            if rendered is None:
                images = None
                break
            images.append(MathImage(*rendered, scale))
        if images:
            for image in images:
                self._lines.append(image)
        else:
            label = markup_label(to_markup(self.latex, display=True), 'math-text')
            label.set_justify(Gtk.Justification.CENTER)
            self._lines.append(label)
        return GLib.SOURCE_REMOVE
