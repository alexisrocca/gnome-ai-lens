"""Window list values and error messages from the extension's D-Bus calls."""

import unittest

from gnome_ai_lens.desktop.capture import MISSING_MESSAGE, OpenWindow, error_message

from gi.repository import Gio


class OpenWindowTest(unittest.TestCase):
    def test_label(self):
        self.assertEqual(OpenWindow(1, 'Firefox', 'Error 502', '').label, 'Firefox — Error 502')
        self.assertEqual(OpenWindow(1, 'Terminal', 'Terminal', '').label, 'Terminal')
        self.assertEqual(OpenWindow(1, '', 'notas.txt', '').label, 'notas.txt')


class ErrorMessageTest(unittest.TestCase):
    def test_missing_or_outdated_extension(self):
        for name in ('org.freedesktop.DBus.Error.ServiceUnknown',
                     'org.freedesktop.DBus.Error.UnknownMethod'):
            error = Gio.DBusError.new_for_dbus_error(name, 'whatever')
            self.assertEqual(error_message(error), MISSING_MESSAGE, name)

    def test_reason_given_by_the_extension(self):
        error = Gio.DBusError.new_for_dbus_error('org.freedesktop.DBus.Error.Failed',
                                                 'la ventana ya no está abierta')
        self.assertEqual(error_message(error), 'la ventana ya no está abierta')


if __name__ == '__main__':
    unittest.main()
