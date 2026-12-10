"""Popover listing the open windows (and the whole screen) to attach one as context."""

from gi.repository import Gio, GObject, Gtk, Pango

SCREEN = ''  # 'picked' value for the whole screen


def app_icon(app_id):
    """The app's icon from its desktop file, or a generic one."""
    info = None
    if app_id:
        try:
            info = Gio.DesktopAppInfo.new(app_id)
        except TypeError:  # PyGObject raises when the constructor returns NULL
            info = None
    icon = info.get_icon() if info else None
    image = Gtk.Image(pixel_size=32)
    if icon:
        image.set_from_gicon(icon)
    else:
        image.set_from_icon_name('application-x-executable-symbolic')
    return image


def picker_row(icon, title, subtitle, value):
    labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
    labels.append(Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                            css_classes=['heading']))
    if subtitle:
        labels.append(Gtk.Label(label=subtitle, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                css_classes=['caption', 'dim-label']))
    box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
    box.append(icon)
    box.append(labels)
    row = Gtk.ListBoxRow(child=box)
    row.value = value
    return row


class WindowPicker(Gtk.Popover):
    """Signals: refresh() each time it opens (answer with set_windows or set_error);
    picked(value): a window id as text, or SCREEN."""

    __gsignals__ = {
        'refresh': (GObject.SignalFlags.RUN_FIRST, None, ()),
        'picked': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self):
        super().__init__()
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE,
                                 css_classes=['navigation-sidebar'])
        self._list.connect('row-activated', self._on_row)
        self._scroller = scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
            max_content_height=380, child=self._list, visible=False)
        self._message = Gtk.Label(wrap=True, max_width_chars=36, xalign=0, margin_start=6,
                                  margin_end=6, css_classes=['dim-label'])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, width_request=320)
        box.append(Gtk.Label(label='Agregar como contexto', xalign=0, margin_start=6,
                             margin_top=4, css_classes=['heading']))
        box.append(scroller)
        box.append(self._message)
        self.set_child(box)
        self.connect('show', lambda _p: self._open())

    @property
    def rows(self):
        return list(self._list)

    def set_windows(self, windows):
        self._clear()
        self._list.append(picker_row(Gtk.Image(icon_name='video-display-symbolic', pixel_size=32),
                                     'Toda la pantalla', 'Lo que se ve ahora, sin este chat', SCREEN))
        for window in windows:
            subtitle = window.title if window.app and window.title != window.app else ''
            self._list.append(picker_row(app_icon(window.app_id), window.app or window.title,
                                         subtitle, str(window.id)))
        self._scroller.set_visible(True)
        self._message.set_visible(not windows)
        self._message.set_label('No hay otras ventanas abiertas.')

    def set_error(self, message):
        self._clear()
        self._message.set_label(message)
        self._message.set_visible(True)

    def _open(self):
        self._clear()
        self._message.set_label('Buscando ventanas…')
        self._message.set_visible(True)
        self.emit('refresh')

    def _clear(self):
        self._list.remove_all()
        self._scroller.set_visible(False)

    def _on_row(self, _list, row):
        self.popdown()
        self.emit('picked', row.value)
