"""Display strings (no GTK, so they can be tested on their own)."""

import datetime
import time

MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
WEEKDAYS = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom']

EFFORT_LABELS = {'low': 'Bajo', 'medium': 'Medio', 'high': 'Alto', 'xhigh': 'Muy alto',
                 'max': 'Máximo', 'ultra': 'Ultra', 'minimal': 'Mínimo'}
WINDOW_TITLES = {'five_hour': 'Sesión de 5 horas', 'seven_day': 'Semana',
                 'seven_day_opus': 'Semana · Opus', 'seven_day_sonnet': 'Semana · Sonnet'}


def when(timestamp, today=None):
    """'Hoy 19:20', 'Ayer 08:05', '3 dic' or '3 dic 2025'."""
    today = today or datetime.date.today()
    day = datetime.date.fromtimestamp(timestamp)
    hour = time.strftime('%H:%M', time.localtime(timestamp))
    days = (today - day).days
    if days == 0:
        return f'Hoy {hour}'
    if days == 1:
        return f'Ayer {hour}'
    label = f'{day.day} {MONTHS[day.month - 1]}'
    return label if day.year == today.year else f'{label} {day.year}'


def effort_label(effort):
    """'Alto'; an unknown level is shown as is, and None as the model's default."""
    if effort is None:
        return 'Predeterminado'
    return EFFORT_LABELS.get(effort, effort)


def tokens(count):
    """'850', '37 k', '1 M', '1,5 M'."""
    if count < 1000:
        return str(count)
    if count < 1_000_000:
        return f'{round(count / 1000)}\u00a0k'
    millions = f'{count / 1_000_000:.1f}'.rstrip('0').rstrip('.').replace('.', ',')
    return f'{millions}\u00a0M'


def percent(fraction):
    """'54 %' (with a non-breaking space, as in Spanish)."""
    return f'{round(fraction * 100)}\u00a0%'


def window_title(window):
    """Name of a plan usage window: 'Sesión de 5 horas', 'Semana'…"""
    return WINDOW_TITLES.get(window, window.replace('_', ' ').capitalize())


def resets(timestamp, now=None):
    """When a usage window starts over: 'hoy a las 23:30', 'mañana a las 10:00',
    'el sáb 13 a las 12:00' (within a week) or 'el 18 dic a las 12:00'."""
    now = time.time() if now is None else now
    day = datetime.date.fromtimestamp(timestamp)
    hour = time.strftime('%H:%M', time.localtime(timestamp))
    days = (day - datetime.date.fromtimestamp(now)).days
    if days <= 0:
        return f'hoy a las {hour}'
    if days == 1:
        return f'mañana a las {hour}'
    if days < 7:
        return f'el {WEEKDAYS[day.weekday()]} {day.day} a las {hour}'
    return f'el {day.day} {MONTHS[day.month - 1]} a las {hour}'


def duration(seconds):
    """'8 s', '1 min 05 s', '12 min'."""
    seconds = int(seconds)
    if seconds < 60:
        return f'{seconds}\u00a0s'
    minutes, seconds = divmod(seconds, 60)
    return f'{minutes}\u00a0min {seconds:02d}\u00a0s' if minutes < 10 else f'{minutes}\u00a0min'
