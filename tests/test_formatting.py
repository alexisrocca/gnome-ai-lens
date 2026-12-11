"""Display strings for usage, limits and effort."""

import datetime
import time
import unittest

from gnome_ai_lens.ui.formatting import (
    ago,
    clock,
    date_group,
    duration,
    effort_label,
    percent,
    resets,
    tokens,
    window_title,
)


def at(day, hour, minute=0):
    return time.mktime(datetime.datetime.combine(day, datetime.time(hour, minute)).timetuple())


class FormattingTest(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(duration(8.7), '8\u00a0s')
        self.assertEqual(duration(65), '1\u00a0min 05\u00a0s')
        self.assertEqual(duration(725), '12\u00a0min')

    def test_clock(self):
        today = datetime.date(2026, 12, 10)
        self.assertEqual(clock(at(today, 9, 5), today), '09:05')
        self.assertEqual(clock(at(datetime.date(2026, 12, 9), 23), today), 'Ayer 23:00')

    def test_ago(self):
        today = datetime.date(2026, 12, 10)  # a Thursday
        now = at(today, 19, 30)
        self.assertEqual(ago(now - 20, now), 'ahora')
        self.assertEqual(ago(at(today, 19, 5), now), 'hace 25\u00a0min')
        self.assertEqual(ago(at(today, 8), now), 'hace 11\u00a0h')
        self.assertEqual(ago(at(datetime.date(2026, 12, 9), 23), now), 'ayer')
        self.assertEqual(ago(at(datetime.date(2026, 12, 7), 10), now), 'lun')
        self.assertEqual(ago(at(datetime.date(2026, 11, 20), 8), now), '20 nov')
        self.assertEqual(ago(at(datetime.date(2025, 3, 1), 8), now), '1 mar 2025')

    def test_date_group(self):
        today = datetime.date(2026, 12, 10)
        self.assertEqual(date_group(at(today, 9), today), 'Hoy')
        self.assertEqual(date_group(at(datetime.date(2026, 12, 9), 23), today), 'Ayer')
        self.assertEqual(date_group(at(datetime.date(2026, 12, 4), 8), today), 'Últimos 7 días')
        self.assertEqual(date_group(at(datetime.date(2026, 11, 20), 8), today), 'Últimos 30 días')
        self.assertEqual(date_group(at(datetime.date(2025, 3, 1), 8), today), 'Anteriores')

    def test_tokens(self):
        self.assertEqual(tokens(850), '850')
        self.assertEqual(tokens(37317), '37 k')
        self.assertEqual(tokens(1_000_000), '1 M')
        self.assertEqual(tokens(1_500_000), '1,5 M')

    def test_percent(self):
        self.assertEqual(percent(0.536), '54 %')
        self.assertEqual(percent(0), '0 %')

    def test_effort_label(self):
        self.assertEqual(effort_label('xhigh'), 'Muy alto')
        self.assertEqual(effort_label(None), 'Predeterminado')
        self.assertEqual(effort_label('ultra'), 'Ultra')
        self.assertEqual(effort_label('turbo'), 'turbo', 'unknown levels are shown as they are')

    def test_window_title(self):
        self.assertEqual(window_title('five_hour'), 'Sesión de 5 horas')
        self.assertEqual(window_title('seven_day'), 'Semana')
        self.assertEqual(window_title('seven_day_haiku'), 'Seven day haiku')

    def test_resets(self):
        today = datetime.date(2026, 12, 9)  # a Wednesday
        now = at(today, 10)
        self.assertEqual(resets(at(today, 23, 30), now), 'hoy a las 23:30')
        self.assertEqual(resets(at(today + datetime.timedelta(days=1), 8), now), 'mañana a las 08:00')
        self.assertEqual(resets(at(today + datetime.timedelta(days=4), 12), now), 'el dom 13 a las 12:00')
        self.assertEqual(resets(at(today + datetime.timedelta(days=9), 12), now), 'el 18 dic a las 12:00')


if __name__ == '__main__':
    unittest.main()
