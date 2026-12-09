"""Display strings (no GTK, so they can be tested on their own)."""

import datetime
import time

MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']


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
