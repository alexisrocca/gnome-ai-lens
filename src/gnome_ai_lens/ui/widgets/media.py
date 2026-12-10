"""Charts and images inside a reply."""

import math
import os
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Graphene, Gtk, Pango

from ...rendering.chart import data_table, parse_chart, render_chart
from .common import code_block, copy_to_clipboard, thumbnail

REMOTE_LIMIT = 20 * 1024 * 1024
REMOTE_TIMEOUT = 20
MAX_WIDTH = 720  # logical pixels; never wider than the chat column anyway


class ScaledImage(Gtk.Widget):
    """A texture shown at a logical size that shrinks, keeping its proportions, when
    there is less room (Gtk.Picture would ask for its full pixel size)."""

    def __init__(self, texture, width, height):
        super().__init__(halign=Gtk.Align.START)
        self._texture = texture
        self._size = (max(1, width), max(1, height))

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        width, height = self._size
        smallest = min(width, 120)
        if orientation == Gtk.Orientation.HORIZONTAL:
            return smallest, width, -1, -1
        if for_size < 0:  # any width: from the narrowest to the full size
            return math.ceil(smallest * height / width), height, -1, -1
        size = math.ceil(min(max(for_size, smallest), width) * height / width)
        return size, size, -1, -1

    def do_snapshot(self, snapshot):
        width, height = self._size
        shown = min(self.get_width(), width)
        snapshot.append_texture(self._texture,
                                Graphene.Rect().init(0, 0, shown, shown * height / width))


def scaled_thumbnail(path, width, height):
    """A thumbnail that fits in width×height and shrinks with the window (down to 120 px
    wide), so a capture never makes the chat wider than the window."""
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, True)
    except GLib.Error:
        return thumbnail(path, width, height)
    image = ScaledImage(Gdk.Texture.new_for_pixbuf(pixbuf), pixbuf.get_width(),
                        pixbuf.get_height())
    image.add_css_class('thumb')
    return image


def _notice(text):
    return Gtk.Label(label=text, xalign=0, wrap=True, css_classes=['caption', 'dim-label'])


def _small_button(icon, label, tooltip):
    return Gtk.Button(child=Adw.ButtonContent(icon_name=icon, label=label), tooltip_text=tooltip,
                      css_classes=['flat', 'message-action'])


class ChartBlock(Gtk.Box):
    """A ```chart block: drawn in the window's colors (redrawn when the theme or the
    scale changes), with its data as a table and a way to save it as an image."""

    def __init__(self, source):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=['chart-block'])
        self.source = source
        self.rendered = False
        self._png = None
        try:
            self.chart = parse_chart(source)
        except ValueError as error:
            self.chart = None
            self.append(_notice(f'No se pudo dibujar el gráfico: {error}.'))
            self.append(code_block(source))
            return
        self._table = data_table(self.chart)
        self._picture = Adw.Bin()
        table = Gtk.Label(label=self._table, xalign=0, yalign=0, selectable=True, focusable=False,
                          css_classes=['monospace', 'chart-table'])
        self._views = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE,
                                vhomogeneous=False, interpolate_size=True)
        self._views.add_named(self._picture, 'chart')
        self._views.add_named(Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 propagate_natural_height=True, child=table), 'data')
        self.append(self._views)
        if self.chart.notes:
            self.append(_notice('Nota: ' + '; '.join(self.chart.notes) + '.'))

        actions = Adw.WrapBox(child_spacing=2, line_spacing=2, css_classes=['chart-actions'])
        self._toggle = _small_button('view-list-bullet-symbolic', 'Ver datos',
                                     'Mostrar los datos del gráfico como tabla')
        self._toggle.connect('clicked', lambda b: self._switch())
        copy = _small_button('edit-copy-symbolic', 'Copiar datos', 'Copiar la tabla de datos')
        copy.connect('clicked', lambda b: copy_to_clipboard(b, self._table))
        self._save = _small_button('document-save-symbolic', 'Guardar imagen',
                                   'Guardar el gráfico como PNG')
        self._save.connect('clicked', lambda b: self._save_png())
        for button in (self._toggle, copy, self._save):
            actions.append(button)
        self.append(actions)

        self._theme_handler = 0
        self.connect('realize', self._on_realize)
        self.connect('unrealize', self._on_unrealize)
        self.connect('notify::scale-factor', lambda *a: self.get_realized() and self._render())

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
        rgba = self.get_color()
        color = '#{:02x}{:02x}{:02x}'.format(*(round(c * 255) for c in (rgba.red, rgba.green, rgba.blue)))
        scale = self.get_scale_factor()
        rendered = render_chart(self.chart, color, Adw.StyleManager.get_default().get_dark(), scale)
        self.rendered = rendered is not None
        self._save.set_visible(self.rendered)
        if rendered is None:  # no matplotlib: the data is still there
            self._views.set_visible_child_name('data')
            self._toggle.set_visible(False)
            return GLib.SOURCE_REMOVE
        self._png, width, height = rendered
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(self._png))
        image = ScaledImage(texture, math.ceil(width / scale), math.ceil(height / scale))
        image.update_property([Gtk.AccessibleProperty.LABEL], [self.chart.title or 'Gráfico'])
        self._picture.set_child(image)
        return GLib.SOURCE_REMOVE

    def _switch(self):
        showing_data = self._views.get_visible_child_name() == 'data'
        self._views.set_visible_child_name('chart' if showing_data else 'data')
        content = self._toggle.get_child()
        content.set_label('Ver datos' if showing_data else 'Ver gráfico')
        content.set_icon_name('view-list-bullet-symbolic' if showing_data else 'image-x-generic-symbolic')

    def _save_png(self):
        if not self._png:
            return
        png = self._png
        name = (self.chart.title or 'grafico').strip().replace('/', '-')[:60] + '.png'
        dialog = Gtk.FileDialog(title='Guardar el gráfico', initial_name=name)

        def chosen(_dialog, result):
            try:
                file = dialog.save_finish(result)
            except GLib.Error:
                return  # cancelled
            file.replace_contents_bytes_async(GLib.Bytes.new(png), None, False,
                                              Gio.FileCreateFlags.REPLACE_DESTINATION, None, None)

        dialog.save(self.get_root(), None, chosen)


def resolve_source(source):
    """('remote', url) or ('local', path) for an image source in a reply."""
    parsed = urllib.parse.urlparse(source)
    if parsed.scheme in ('http', 'https'):
        return 'remote', source
    if parsed.scheme == 'file':
        return 'local', urllib.parse.unquote(parsed.path)
    path = Path(os.path.expanduser(urllib.parse.unquote(source)))
    return 'local', str(path if path.is_absolute() else Path.home() / path)


class ImageBlock(Gtk.Box):
    """An image the reply shows with ![description](source). Local files are loaded
    right away; images from the internet only when the user asks, since loading a URL
    the agent wrote can send data to whoever owns it."""

    def __init__(self, description, source):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=['image-block'])
        self.description, self.source = description, source
        self.kind, self.location = resolve_source(source)
        self.loaded = False
        self._frame = Adw.Bin()
        self.append(self._frame)
        if description:
            self.append(Gtk.Label(label=description, xalign=0, wrap=True,
                                  css_classes=['caption', 'dim-label']))
        if self.kind == 'local':
            self._frame.set_child(Adw.Spinner(halign=Gtk.Align.START))
            Gio.File.new_for_path(self.location).load_bytes_async(None, self._local_loaded)
        else:
            host = urllib.parse.urlparse(self.location).hostname or self.location
            button = Gtk.Button(child=Adw.ButtonContent(icon_name='image-x-generic-symbolic',
                                                        label=f'Cargar imagen de {host}'),
                                tooltip_text=self.location, halign=Gtk.Align.START,
                                css_classes=['pill', 'small-pill'])
            button.connect('clicked', lambda b: self._fetch())
            self._frame.set_child(button)

    def _local_loaded(self, file, result):
        try:
            data, _etag = file.load_bytes_finish(result)
        except GLib.Error as error:
            self._failed(error.message)
            return
        self._show(data)

    def _fetch(self):
        self._frame.set_child(Adw.Spinner(halign=Gtk.Align.START))
        url = self.location

        def download():
            try:
                request = urllib.request.Request(url, headers={'User-Agent': 'GNOME-AI-Lens'})
                with urllib.request.urlopen(request, timeout=REMOTE_TIMEOUT) as response:  # noqa: S310
                    data = response.read(REMOTE_LIMIT + 1)
                if len(data) > REMOTE_LIMIT:
                    raise OSError('la imagen es demasiado grande')
                GLib.idle_add(lambda: self._show(GLib.Bytes.new(data)) or False)
            except (OSError, ValueError) as error:
                reason = str(error)  # `error` no longer exists when the callback runs
                GLib.idle_add(lambda: self._failed(reason) or False)

        threading.Thread(target=download, daemon=True).start()

    def _show(self, data):
        try:
            texture = Gdk.Texture.new_from_bytes(data)
        except GLib.Error:
            self._failed('no es una imagen')
            return
        self.loaded = True
        scale = self.get_scale_factor() or 1
        width, height = texture.get_width(), texture.get_height()
        # Screenshots taken on a HiDPI screen keep their real size.
        shown = min(math.ceil(width / scale), MAX_WIDTH)
        image = ScaledImage(texture, shown, math.ceil(shown * height / width))
        image.update_property([Gtk.AccessibleProperty.LABEL], [self.description or 'Imagen'])
        button = Gtk.Button(child=image, halign=Gtk.Align.START,
                            tooltip_text=f'Abrir {self.source}', css_classes=['flat', 'media-button'])
        button.connect('clicked', lambda b: self._open())
        self._frame.set_child(button)

    def _failed(self, reason):
        what = f'«{self.description}»' if self.description else 'la imagen'
        label = _notice(f'No se pudo mostrar {what} ({self.source}): {reason}.')
        label.set_ellipsize(Pango.EllipsizeMode.NONE)
        self._frame.set_child(label)

    def _open(self):
        uri = (Gio.File.new_for_path(self.location).get_uri() if self.kind == 'local'
               else self.location)
        Gtk.UriLauncher.new(uri).launch(self.get_root(), None, None)
