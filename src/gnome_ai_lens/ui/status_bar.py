"""Bar under the composer: agent and effort selectors, context window and plan usage limits."""

import math
import time

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from ..conversation.providers import DEFAULT, PROVIDERS
from .formatting import effort_label, percent, resets, tokens, window_title

WARNING = 0.8    # from here on, usage is shown in orange
CRITICAL = 0.95  # and from here on, in red
_WARNING_RGBA = '#e66100'
AGENT_TOOLTIP = ('Con quién hablar. Cada conversación sigue con el asistente con el que '
                 'empezó; elegir otro empieza una conversación nueva.')
_CRITICAL_RGBA = '#e01b24'


def level(fraction):
    """'normal', 'warning' or 'critical'."""
    if fraction >= CRITICAL:
        return 'critical'
    return 'warning' if fraction >= WARNING else 'normal'


def _rgba(spec):
    color = Gdk.RGBA()
    color.parse(spec)
    return color


class UsageRing(Gtk.DrawingArea):
    """Small pie-like ring that fills with a fraction (None: empty and dimmed)."""

    def __init__(self, size=16):
        super().__init__(content_width=size, content_height=size, valign=Gtk.Align.CENTER)
        self._fraction = None
        self.set_draw_func(self._draw)
        Adw.StyleManager.get_default().connect('notify', lambda *_a: self.queue_draw())

    def set_fraction(self, fraction):
        self._fraction = fraction
        self.queue_draw()

    def _draw(self, _area, cr, width, height):
        line = 2.5
        radius = min(width, height) / 2 - line / 2
        cx, cy = width / 2, height / 2
        fg = self.get_color()
        cr.set_line_width(line)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.2)
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.stroke()
        if not self._fraction:
            return
        cr.set_line_cap(1)  # round
        color = {'warning': _rgba(_WARNING_RGBA), 'critical': _rgba(_CRITICAL_RGBA)}.get(
            level(self._fraction)) or self._accent(fg)
        cr.set_source_rgba(color.red, color.green, color.blue, 1)
        start = -math.pi / 2
        cr.arc(cx, cy, radius, start, start + 2 * math.pi * max(self._fraction, 0.02))
        cr.stroke()

    @staticmethod
    def _accent(fallback):
        manager = Adw.StyleManager.get_default()
        getter = getattr(manager, 'get_accent_color_rgba', None)  # libadwaita 1.6+
        return getter() if getter else fallback


def usage_bar():
    bar = Gtk.LevelBar(min_value=0, max_value=1, hexpand=True)
    for name in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, Gtk.LEVEL_BAR_OFFSET_FULL):
        bar.remove_offset_value(name)
    # A block takes the class of the first offset at or above its value.
    bar.add_offset_value('usage-normal', WARNING)
    bar.add_offset_value('usage-warning', CRITICAL)
    bar.add_offset_value('usage-critical', 1.0)
    return bar


class Meter(Gtk.Box):
    """Title and value on one line, a bar, and a caption below."""

    def __init__(self, title):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._title = Gtk.Label(label=title, xalign=0, hexpand=True, css_classes=['heading'])
        self._value = Gtk.Label(xalign=1, css_classes=['numeric', 'dim-label'])
        top = Gtk.Box(spacing=12)
        top.append(self._title)
        top.append(self._value)
        self._bar = usage_bar()
        self._caption = Gtk.Label(xalign=0, wrap=True, max_width_chars=40,
                                  css_classes=['caption', 'dim-label'])
        for child in (top, self._bar, self._caption):
            self.append(child)

    def update(self, title, value, fraction, caption):
        self._title.set_label(title)
        self._value.set_label(value)
        self._bar.set_value(fraction or 0)
        self._bar.set_sensitive(fraction is not None)
        self._caption.set_label(caption)
        self._caption.set_visible(bool(caption))


class StatusBar(Gtk.Box):
    """Signals: provider-changed(id) and effort-changed(level), with '' for the model's
    default. compact: shorter labels, for narrow windows. minimal (the immersive view):
    one selector for agent, model and effort ("Opus · medio"), the usage in numbers
    only when it nears a limit, and how to close the view."""

    __gsignals__ = {
        'provider-changed': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        'model-changed': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        'effort-changed': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }
    compact = GObject.Property(type=bool, default=False)
    minimal = GObject.Property(type=bool, default=False)

    def __init__(self):
        super().__init__(spacing=6, margin_start=14, margin_end=14, margin_bottom=6,
                         css_classes=['status-bar'])
        self._context = None
        self._limits = []
        self._limits_time = None
        self._provider = DEFAULT
        self._models: list[tuple[str, str]] = list(DEFAULT.models)
        self._model = ''
        self._effort_text = effort_label(None)
        for name in ('compact', 'minimal'):
            self.connect(f'notify::{name}', lambda *_a: self._show_effort()
                         or self._show_provider() or self._refresh())

        self._provider_action = Gio.SimpleAction.new_stateful(
            'provider', GLib.VariantType.new('s'), GLib.Variant('s', DEFAULT.id))
        self._provider_action.connect('change-state', self._on_provider)
        self._effort_action = Gio.SimpleAction.new_stateful(
            'effort', GLib.VariantType.new('s'), GLib.Variant('s', ''))
        self._effort_action.connect('change-state', self._on_effort)
        self._model_action = Gio.SimpleAction.new_stateful(
            'model', GLib.VariantType.new('s'), GLib.Variant('s', ''))
        self._model_action.connect('change-state', self._on_model)
        actions = Gio.SimpleActionGroup()
        actions.add_action(self._provider_action)
        actions.add_action(self._model_action)
        actions.add_action(self._effort_action)
        self.insert_action_group('status', actions)

        self._provider_button = Gtk.MenuButton(
            always_show_arrow=True, css_classes=['flat', 'status-button'],
            tooltip_text=AGENT_TOOLTIP)

        # Can shorten itself, so the bar never sets a minimum width for the window.
        self._effort_label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, width_chars=4)
        self._effort_button = Gtk.MenuButton(
            child=self._effort_label, always_show_arrow=True,
            css_classes=['flat', 'status-button'])

        self._ring = UsageRing()
        self._context_label = Gtk.Label(css_classes=['numeric'])
        self._limit_label = Gtk.Label(css_classes=['numeric'], visible=False)
        usage_box = Gtk.Box(spacing=6)
        for child in (self._ring, self._context_label, self._limit_label):
            usage_box.append(child)
        self._context_meter = Meter('Contexto')
        self._limit_meters = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._limits_caption = Gtk.Label(xalign=0, wrap=True, max_width_chars=40,
                                         css_classes=['caption', 'dim-label'])
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, width_request=280,
                          margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        details.append(self._context_meter)
        details.append(Gtk.Separator())
        details.append(Gtk.Label(label='Límites de uso del plan', xalign=0, css_classes=['heading']))
        details.append(self._limit_meters)
        details.append(self._limits_caption)
        popover = Gtk.Popover(child=details)
        popover.connect('show', lambda _p: self._refresh())
        self._usage_button = Gtk.MenuButton(
            child=usage_box, popover=popover, halign=Gtk.Align.END, hexpand=True,
            tooltip_text='Uso de la ventana de contexto y límites del plan',
            css_classes=['flat', 'status-button'])

        # Only in the immersive view, which has no close button.
        self._close_hint = Gtk.Box(spacing=6, visible=False, css_classes=['close-hint'])
        self._close_hint.append(Gtk.Label(label='Esc', css_classes=['key-hint']))
        self._close_hint.append(Gtk.Label(label='cerrar'))

        self.append(self._provider_button)
        self.append(self._effort_button)
        self.append(self._usage_button)
        self.append(self._close_hint)
        self.set_provider(DEFAULT)

    # --- what the window tells it

    def set_provider(self, provider):
        """The agent of the current conversation: its name, effort levels and texts."""
        self._provider = provider
        self._provider_action.set_state(GLib.Variant('s', provider.id))
        self._models = list(provider.models)
        self._show_provider()
        self._effort_button.set_menu_model(self._effort_menu())
        self._effort_button.set_tooltip_text(f'Cuánto razona {provider.name} antes de responder')
        self.set_effort(None, None)
        self._refresh()

    def _effort_menu(self, menu=None):
        """The effort levels, in their own menu or added to another one."""
        menu = menu or Gio.Menu()
        levels = Gio.Menu()
        for effort in self._provider.efforts:
            levels.append(effort_label(effort), f"status.effort('{effort}')")
        menu.append_section('Esfuerzo', levels)
        default = Gio.Menu()
        default.append('Predeterminado del modelo', "status.effort('')")
        menu.append_section(None, default)
        return menu

    def set_models(self, models, current):
        """The current agent's models [(id, name)] and the chosen one (None: default)."""
        if models:
            self._models = list(models)
        self._model = current or ''
        self._model_action.set_state(GLib.Variant('s', self._model))
        self._show_provider()

    def _show_provider(self):
        provider = self._provider
        agents = Gio.Menu()
        for other in PROVIDERS.values():
            agents.append(f'{other.name} ({other.program})', f"status.provider('{other.id}')")
        models = Gio.Menu()
        models.append('Predeterminado', "status.model('')")
        known = dict(self._models)
        if self._model and self._model not in known:
            known[self._model] = self._model
        for model_id, name in known.items():
            models.append(name, f"status.model({GLib.Variant('s', model_id).print_(False)})")
        menu = Gio.Menu()
        menu.append_section('Asistente', agents)
        menu.append_section(f'Modelo de {provider.name}', models)
        if self.minimal:
            self._effort_menu(menu)
        self._provider_button.set_menu_model(menu)
        name = known.get(self._model)
        if self.minimal:
            effort = self._effort_text
            label = name or provider.name
            if effort != effort_label(None):
                label = f'{label} · {effort.lower()}'
        else:
            label = provider.name if self.compact or not name else f'{provider.name} · {name}'
        self._provider_button.set_label(label)
        self._effort_button.set_visible(not self.minimal)
        for side in ('margin-start', 'margin-end'):  # the composer's edges
            self.set_property(side, 12 if self.minimal else 14)
        self._close_hint.set_visible(self.minimal)
        self._provider_button.set_tooltip_text(
            f'Asistente, modelo y esfuerzo. {AGENT_TOOLTIP}' if self.minimal else AGENT_TOOLTIP)

    def set_effort(self, configured, effective):
        """configured: the user's choice (None: the model's default); effective: the
        level in effect, if known."""
        self._effort_action.set_state(GLib.Variant('s', configured or ''))
        self._effort_text = effort_label(effective or configured)
        self._show_effort()
        if self.minimal:
            self._show_provider()

    def set_context(self, usage):
        self._context = usage
        self._refresh()

    def set_limits(self, limits):
        self._limits = list(limits)
        self._limits_time = time.time()
        self._refresh()

    # --- internals

    def _show_effort(self):
        text = self._effort_text
        if self.compact:
            self._effort_label.set_label('Predet.' if text == effort_label(None) else text)
        else:
            self._effort_label.set_label(f'Esfuerzo: {text}')

    def _on_provider(self, action, value):
        if value.get_string() != action.get_state().get_string():
            self.emit('provider-changed', value.get_string())  # the window calls set_provider

    def _on_model(self, action, value):
        if value.get_string() != action.get_state().get_string():
            self.emit('model-changed', value.get_string())  # the window calls set_models

    def _on_effort(self, action, value):
        if value.get_string() != action.get_state().get_string():
            action.set_state(value)
            self.emit('effort-changed', value.get_string())

    def _refresh(self):
        now = time.time()
        usage = self._context
        fraction = usage.fraction if usage else None
        self._ring.set_fraction(fraction)
        # The ring says what it is (and the tooltip); the label only gives the amount.
        self._context_label.set_label(percent(fraction) if usage else '—')
        if usage:
            self._context_meter.update(
                'Contexto', f'{tokens(usage.used)} / {tokens(usage.limit)}', fraction,
                f'{percent(fraction)} de la ventana de contexto del modelo. '
                + self._provider.compacts)
        else:
            self._context_meter.update('Contexto', '—', None, self._provider.context_hint)

        limits = [limit.current(now) for limit in self._limits]
        while child := self._limit_meters.get_first_child():
            self._limit_meters.remove(child)
        for limit in limits:
            meter = Meter(window_title(limit.window))
            value = percent(limit.utilization) if limit.utilization is not None else '—'
            caption = f'Se renueva {resets(limit.resets_at, now)}.' if limit.resets_at else ''
            if limit.status == 'rejected':
                caption = 'Límite alcanzado. ' + caption
            meter.update(window_title(limit.window), value, limit.utilization, caption)
            self._limit_meters.append(meter)
        self._limit_meters.set_visible(bool(limits))
        if limits:
            updated = time.strftime('%H:%M', time.localtime(self._limits_time))
            self._limits_caption.set_label(f'Actualizado a las {updated}, con el último mensaje.')
        else:
            self._limits_caption.set_label(self._provider.limits_hint)

        main = next((limit for limit in limits if limit.utilization is not None), None)
        if self.minimal:  # numbers only near a limit, and saying what they are
            near = fraction is not None and level(fraction) != 'normal'
            self._context_label.set_visible(near)
            if near:
                self._context_label.set_label(f'Contexto {percent(fraction)}')
            if main and level(main.utilization) == 'normal':
                main = None
        else:
            self._context_label.set_visible(True)
        self._limit_label.set_visible(main is not None)
        if main and self.minimal:
            dot = '· ' if self._context_label.get_visible() else ''
            self._limit_label.set_label(f'{dot}{window_title(main.window)}: '
                                        f'{percent(main.utilization)}')
        elif main:
            short = '5 h' if main.window == 'five_hour' else window_title(main.window)
            separator = ' ' if self.compact else ': '
            self._limit_label.set_label(f'· {short}{separator}{percent(main.utilization)}')
        if main:
            for name in ('warning', 'critical'):
                self._limit_label.remove_css_class(f'usage-{name}')
            if level(main.utilization) != 'normal':
                self._limit_label.add_css_class(f'usage-{level(main.utilization)}')
