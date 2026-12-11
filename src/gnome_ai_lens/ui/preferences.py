"""Preferences: model, permissions, captures, shortcuts and history.

Changes are saved to config.json immediately and apply from the next message
(the Claude Code session restarts, resuming the same conversation).
"""

import os

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from ..config import save_config
from ..desktop.shortcuts import SHORTCUTS, extension_settings
from .immersive import OPACITY_RANGE, frosted_opacity

MODELS = [(None, 'El de Claude Code'), ('opus', 'Opus'), ('sonnet', 'Sonnet'), ('haiku', 'Haiku')]

# (Claude Code tools, title, subtitle, dangerous)
TOOL_GROUPS = [
    (['Read'], 'Leer archivos', None, False),
    (['Glob', 'Grep'], 'Buscar en archivos', None, False),
    (['WebSearch'], 'Buscar en la web', None, False),
    (['WebFetch'], 'Abrir páginas web', None, False),
    (['Edit', 'Write'], 'Modificar archivos',
     'Claude podrá crear y cambiar archivos sin preguntarte', True),
    (['Bash'], 'Ejecutar comandos',
     'Claude podrá ejecutar cualquier comando sin preguntarte', True),
]


def home_short(path):
    home = os.path.expanduser('~')
    return '~' + path[len(home):] if path == home or path.startswith(home + '/') else path


class ShortcutDialog(Adw.Dialog):
    """Captures a key combination. Esc cancels, Backspace disables the shortcut."""

    def __init__(self, title, on_set):
        super().__init__(title=title, content_width=380)
        self._on_set = on_set
        page = Adw.StatusPage(icon_name='preferences-desktop-keyboard-shortcuts-symbolic',
                              title='Apretá la combinación nueva',
                              description='Esc para cancelar · Retroceso para desactivarlo',
                              css_classes=['compact'])
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self._on_key)
        self.add_controller(keys)

    def _on_key(self, _controller, keyval, _keycode, state):
        mods = state & Gtk.accelerator_get_default_mod_mask()
        keyval = Gdk.keyval_to_lower(keyval)
        if not mods and keyval == Gdk.KEY_Escape:
            self.close()
        elif not mods and keyval == Gdk.KEY_BackSpace:
            self._on_set('')
            self.close()
        elif mods and Gtk.accelerator_valid(keyval, mods):
            self._on_set(Gtk.accelerator_name(keyval, mods))
            self.close()
        return True


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, window):
        super().__init__(title='Preferencias', search_enabled=False)
        self._window = window
        self._config = window.config
        self._changed = False
        page = Adw.PreferencesPage()
        for group in (self._claude_group(), self._tools_group(), self._appearance_group(),
                      self._shortcuts_group(), self._history_group()):
            page.add(group)
        self.add(page)
        self.connect('closed', self._on_closed)

    # --- groups

    def _claude_group(self):
        group = Adw.PreferencesGroup(title='Claude',
                                     description='Los cambios se aplican desde el próximo mensaje.')
        models = list(MODELS)
        current = self._config.get('model')
        if current not in [m for m, _ in models]:
            models.append((current, current))
        model = Adw.ComboRow(title='Modelo', model=Gtk.StringList.new([n for _, n in models]),
                             selected=[m for m, _ in models].index(current))
        model.connect('notify::selected',
                      lambda row, _p: self._set('model', models[row.get_selected()][0]))
        group.add(model)

        self._workdir = Adw.ActionRow(title='Carpeta de trabajo',
                                      subtitle=home_short(os.path.expanduser(self._config['workdir'])))
        choose = Gtk.Button(icon_name='folder-open-symbolic', tooltip_text='Elegir carpeta',
                            valign=Gtk.Align.CENTER, css_classes=['flat'])
        choose.connect('clicked', self._choose_workdir)
        self._workdir.add_suffix(choose)
        self._workdir.set_activatable_widget(choose)
        group.add(self._workdir)

        mcp = Adw.SwitchRow(title='Servidores MCP', active=bool(self._config.get('mcp')),
                            subtitle='Usar los de tu Claude Code. Arranca más lento.')
        mcp.connect('notify::active', lambda row, _p: self._set('mcp', row.get_active()))
        group.add(mcp)

        size = Adw.SpinRow.new_with_range(512, 4000, 100)
        size.set_title('Tamaño máximo de las capturas')
        size.set_subtitle('Lado más largo, en píxeles. Más grande: más detalle y más tokens.')
        size.set_value(self._config.get('max_image_side', 2000))
        size.connect('notify::value', lambda row, _p: self._set('max_image_side', int(row.get_value())))
        group.add(size)

        idle = Adw.SpinRow.new_with_range(0, 240, 5)
        idle.set_title('Cerrar Claude Code sin uso')
        idle.set_subtitle('Minutos; libera memoria y se retoma con el mismo contexto. 0: nunca.')
        idle.set_value(self._config.get('idle_minutes') or 0)
        idle.connect('notify::value', lambda row, _p: self._set_idle(int(row.get_value())))
        group.add(idle)
        return group

    def _appearance_group(self):
        group = Adw.PreferencesGroup(title='Apariencia')
        styles = [('frosted', 'Esmerilado'), ('shade', 'Degradado')]
        keys = [key for key, _ in styles]
        current = self._config.get('immersive_style')
        style = Adw.ComboRow(title='Vista inmersiva',
                             subtitle='Esmerilado: desenfoca lo que queda detrás del chat. '
                                      'Degradado: sin desenfoque, más oscuro.',
                             model=Gtk.StringList.new([name for _, name in styles]),
                             selected=keys.index(current) if current in keys else 0)
        group.add(style)
        self._style_row = style
        # How dark the frosted panel is, over the blur.
        low, high = OPACITY_RANGE
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 5)
        scale.set_value(frosted_opacity(self._config))
        scale.set_round_digits(0)
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.LEFT)
        scale.set_format_value_func(lambda _s, value: f'{value:.0f} %')
        scale.set_size_request(220, -1)
        scale.set_valign(Gtk.Align.CENTER)
        scale.connect('value-changed',
                      lambda s: self._set_appearance('immersive_opacity', round(s.get_value())))
        opacity = Adw.ActionRow(title='Opacidad del panel',
                                subtitle='Más alta, más oscuro el fondo del chat')
        opacity.add_suffix(scale)
        group.add(opacity)
        self._opacity_scale = scale

        def style_chosen(row, _pspec):
            key = keys[row.get_selected()]
            opacity.set_visible(key == 'frosted')
            self._set_appearance('immersive_style', key)

        opacity.set_visible(keys[style.get_selected()] == 'frosted')
        style.connect('notify::selected', style_chosen)
        return group

    def _tools_group(self):
        group = Adw.PreferencesGroup(title='Sin pedir permiso',
                                     description='Lo que no esté activado pide permiso en la '
                                                 'ventana cada vez.')
        allowed = self._config.get('auto_allow') or []
        for tools, title, subtitle, dangerous in TOOL_GROUPS:
            row = Adw.SwitchRow(title=title, subtitle=subtitle or '',
                                active=all(t in allowed for t in tools))
            if dangerous:
                row.add_prefix(Gtk.Image(icon_name='dialog-warning-symbolic',
                                         css_classes=['warning']))
            row.connect('notify::active', lambda r, _p, tools=tools: self._set_tools(tools, r.get_active()))
            group.add(row)
        return group

    def _shortcuts_group(self):
        group = Adw.PreferencesGroup(title='Atajos')
        settings = extension_settings()
        if settings is None:
            group.add(Adw.ActionRow(title='La extensión no está instalada',
                                    subtitle='Los atajos los registra la extensión de GNOME Shell.'))
            return group
        for key, title in SHORTCUTS:
            accel = (settings.get_strv(key) or [''])[0]
            label = Gtk.ShortcutLabel(accelerator=accel, disabled_text='Desactivado',
                                      valign=Gtk.Align.CENTER)
            row = Adw.ActionRow(title=title, activatable=True)
            row.add_suffix(label)
            row.connect('activated', lambda r, key=key, title=title, label=label:
                        ShortcutDialog(title, lambda a: self._set_shortcut(settings, key, label, a))
                        .present(self))
            group.add(row)
        schema = settings.props.settings_schema
        if schema.has_key('hot-corner') and schema.has_key('hot-corner-position'):  # not in older ones
            group.add(self._corner_row(settings))
        return group

    def _corner_row(self, settings):
        """The screen corner that opens the immersive view, or none (the top-left one is
        GNOME's)."""
        corners = [(None, 'Desactivada'), ('bottom-right', 'Inferior derecha'),
                   ('top-right', 'Superior derecha'), ('bottom-left', 'Inferior izquierda')]
        keys = [key for key, _ in corners]
        current = settings.get_string('hot-corner-position') if settings.get_boolean('hot-corner') else None
        row = Adw.ComboRow(title='Esquina activa',
                           subtitle='Empujar el puntero contra ella abre la vista inmersiva',
                           model=Gtk.StringList.new([name for _, name in corners]),
                           selected=keys.index(current) if current in keys else 1)

        def chosen(row, _pspec):
            key = keys[row.get_selected()]
            if key:
                settings.set_string('hot-corner-position', key)
            settings.set_boolean('hot-corner', key is not None)

        row.connect('notify::selected', chosen)
        self._corner_combo = row
        return row

    def _history_group(self):
        group = Adw.PreferencesGroup(title='Historial')
        titles = Adw.SwitchRow(title='Títulos breves',
                               subtitle='Después de la primera respuesta, el asistente le pone '
                                        'un título a la conversación. Usa unos pocos tokens.',
                               active=bool(self._config.get('smart_titles')))
        titles.connect('notify::active', lambda row, _p: self._set_now('smart_titles',
                                                                       row.get_active()))
        group.add(titles)
        folder = str(self._window.history.directory)
        location = Adw.ActionRow(title='Carpeta', subtitle=home_short(folder))
        open_folder = Gtk.Button(icon_name='folder-open-symbolic', tooltip_text='Abrir carpeta',
                                 valign=Gtk.Align.CENTER, css_classes=['flat'])
        open_folder.connect('clicked', lambda b: self._open_folder(folder))
        location.add_suffix(open_folder)
        group.add(location)
        clear = Adw.ButtonRow(title='Borrar todo el historial', css_classes=['destructive-action'])
        clear.connect('activated', self._confirm_clear)
        group.add(clear)
        return group

    # --- changes

    def _set(self, key, value):
        if self._config.get(key) != value:
            self._config[key] = value
            self._changed = True
            save_config(self._config, self._window.config_path)

    def _set_now(self, key, value):
        """A setting read when it is used: nothing to restart."""
        self._config[key] = value
        save_config(self._config, self._window.config_path)

    def _set_idle(self, minutes):
        """No restart needed: the new timeout applies from the next turn."""
        changed = self._changed
        self._set('idle_minutes', minutes)
        self._changed = changed

    def _set_appearance(self, key, value):
        """Applied at once, with no restart."""
        changed = self._changed
        self._set(key, value)
        self._changed = changed
        self._window.appearance_changed()

    def _set_tools(self, tools, enabled):
        allowed = [t for t in self._config.get('auto_allow') or [] if t not in tools]
        self._set('auto_allow', allowed + tools if enabled else allowed)

    def _set_shortcut(self, settings, key, label, accel):
        settings.set_strv(key, [accel] if accel else [])
        label.set_accelerator(accel)

    def _choose_workdir(self, _button):
        dialog = Gtk.FileDialog(title='Carpeta de trabajo',
                                initial_folder=Gio.File.new_for_path(
                                    os.path.expanduser(self._config['workdir'])))

        def chosen(dlg, result):
            try:
                folder = dlg.select_folder_finish(result)
            except GLib.Error:
                return  # cancelled
            path = home_short(folder.get_path())
            self._workdir.set_subtitle(path)
            self._set('workdir', path)

        dialog.select_folder(self._window, None, chosen)

    def _open_folder(self, folder):
        os.makedirs(folder, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(folder)).launch(self._window, None, None)

    def _confirm_clear(self, _row):
        dialog = Adw.AlertDialog(heading='¿Borrar todo el historial?',
                                 body='Se borran todas las conversaciones y sus capturas. '
                                      'No se puede deshacer.')
        dialog.add_response('cancel', 'Cancelar')
        dialog.add_response('clear', 'Borrar todo')
        dialog.set_response_appearance('clear', Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect('response', lambda d, response: response == 'clear' and self._clear())
        dialog.present(self)

    def _clear(self):
        self._window.history.clear()
        self._window.reload_history()

    def _on_closed(self, _dialog):
        if self._changed:
            # Claude Code reads its settings at startup: restart it in the same conversation.
            self._window.controller.restart_session()
