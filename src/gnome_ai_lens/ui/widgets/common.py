"""Shared message pieces: markup labels, code and diff blocks, and thumbnails."""

import os
import re

import gi
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

try:  # optional: syntax highlighting
    gi.require_version('GtkSource', '5')
    from gi.repository import GtkSource
except (ImportError, ValueError):
    GtkSource = None

# What people write after ``` -> GtkSourceView language id.
LANGUAGE_ALIASES = {
    'py': 'python3', 'python': 'python3', 'javascript': 'js', 'jsx': 'js', 'mjs': 'js',
    'ts': 'typescript', 'tsx': 'typescript', 'bash': 'sh', 'shell': 'sh', 'zsh': 'sh',
    'console': 'sh', 'c++': 'cpp', 'cxx': 'cpp', 'hpp': 'cpp', 'h': 'c', 'rs': 'rust',
    'yml': 'yaml', 'md': 'markdown', 'patch': 'diff', 'golang': 'go', 'kt': 'kotlin',
    'rb': 'ruby', 'cs': 'csharp', 'docker': 'dockerfile', 'make': 'makefile',
    'htm': 'html', 'svg': 'xml', 'conf': 'ini', 'cfg': 'ini',
}
LANGUAGE_NAMES = {'python3': 'Python', 'js': 'JavaScript', 'sh': 'Shell', 'cpp': 'C++'}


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


def keycaps(accel):
    """The shortcut drawn as keys (libadwaita 1.8+), or as text."""
    if accel and hasattr(Adw, 'ShortcutLabel'):
        return Adw.ShortcutLabel(accelerator=accel, valign=Gtk.Align.CENTER)
    ok, keyval, mods = Gtk.accelerator_parse(accel) if accel else (False, 0, 0)
    return Gtk.Label(label=Gtk.accelerator_get_label(keyval, mods) if ok else '',
                     css_classes=['dim-label'])


def copy_button(text, tooltip='Copiar'):
    button = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text=tooltip,
                        halign=Gtk.Align.END, valign=Gtk.Align.START,
                        css_classes=['flat', 'circular', 'block-copy'])

    def copied(_button):
        copy_to_clipboard(button, text)
        button.set_icon_name('object-select-symbolic')  # a check, for a moment
        GLib.timeout_add(1500, lambda: button.set_icon_name('edit-copy-symbolic') or False)

    button.connect('clicked', copied)
    return button


def source_language(name):
    """The GtkSourceView language for what followed ``` (None if unknown or no GtkSource)."""
    if GtkSource is None or not name:
        return None
    manager = GtkSource.LanguageManager.get_default()
    name = name.strip().lower()
    return (manager.get_language(LANGUAGE_ALIASES.get(name, name))
            or manager.guess_language(f'file.{name}', None))


def language_label(name, language=None):
    """How a code block's language is named: 'Python', 'Rust'…"""
    if language is not None:
        return LANGUAGE_NAMES.get(language.get_id(), language.get_name())
    return name


class HighlightedCode(Gtk.ScrolledWindow):
    """Read-only GtkSourceView with the language's colors, following light and dark."""

    def __init__(self, text, language):
        super().__init__(vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        self._buffer = GtkSource.Buffer(language=language, highlight_matching_brackets=False)
        self._buffer.set_text(text)
        view = GtkSource.View(buffer=self._buffer, editable=False, cursor_visible=False,
                              monospace=True, top_margin=8, bottom_margin=8, left_margin=10,
                              right_margin=10, css_classes=['code-view'])
        self.set_child(view)
        self._handler = 0
        self.connect('realize', self._on_realize)
        self.connect('unrealize', self._on_unrealize)

    def _on_realize(self, _widget):
        style = Adw.StyleManager.get_default()
        self._handler = style.connect('notify::dark', lambda *a: self._apply_scheme())
        self._apply_scheme()

    def _on_unrealize(self, _widget):
        if self._handler:
            Adw.StyleManager.get_default().disconnect(self._handler)
            self._handler = 0

    def _apply_scheme(self):
        dark = Adw.StyleManager.get_default().get_dark()
        scheme = GtkSource.StyleSchemeManager.get_default().get_scheme(
            'Adwaita-dark' if dark else 'Adwaita')
        if scheme:
            self._buffer.set_style_scheme(scheme)


def code_block(text, language_name='', title=None):
    """A code block: highlighted when the language is known and GtkSourceView is
    installed, under a strip with its language (or title) and a copy button."""
    language = source_language(language_name)
    if language is not None:
        content = HighlightedCode(text, language)
    else:
        label = Gtk.Label(label=text, xalign=0, yalign=0, selectable=True, focusable=False,
                          css_classes=['monospace', 'code-text'])
        content = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER,
                                     hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                     propagate_natural_height=True, child=label)
    header = Gtk.Box(css_classes=['code-header'])
    name = title or (language_label(language_name, language) if language_name else 'Código')
    header.append(Gtk.Label(label=name, xalign=0, hexpand=True,
                            css_classes=['caption', 'code-language']))
    header.append(copy_button(text))
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['code-block'])
    box.append(header)
    box.append(content)
    return box


def diff_block(lines, max_height=320):
    """Unified diff lines with removed lines in red and added ones in green."""
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    for line in lines:
        css = ['monospace', 'diff-line']
        if line.startswith('@@'):
            css.append('diff-hunk')
        elif line.startswith('+'):
            css.append('diff-add')
        elif line.startswith(('-', '−')):
            css.append('diff-del')
        rows.append(Gtk.Label(label=line or ' ', xalign=0, selectable=True, focusable=False,
                              css_classes=css))
    # A vertical scrollbar makes the box at least ~60 px tall: only for long diffs.
    long_diff = len(lines) * 20 > max_height
    scroller = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=max_height,
                                  vscrollbar_policy=Gtk.PolicyType.AUTOMATIC if long_diff
                                  else Gtk.PolicyType.NEVER, child=rows)
    overlay = Gtk.Overlay(child=scroller, css_classes=['code-block', 'diff-block'])
    overlay.add_overlay(copy_button('\n'.join(lines), 'Copiar el cambio'))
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
