"""Prueba de integración: la app real en un compositor headless, con el claude falso.

La corre tests/run_ui_check.sh (mutter --headless y un D-Bus propio); no toca la
configuración ni el historial del usuario. Con SCREENSHOTS=<carpeta> guarda capturas.

Recorre: captura adjunta → respuesta guardada → permiso → conversación nueva →
reabrir (--resume) → sesión perdida (transcripción) → recargar del disco →
preferencias → pedido de captura por D-Bus a una extensión simulada → fórmulas →
cierre por inactividad y --resume.
"""

import os
import sys
import tempfile
import traceback
from pathlib import Path

from claude_lens.app import LensApp  # noqa: I001 (fija versiones de gi)
from claude_lens.capture import SHELL_BUS, SHELL_IFACE, SHELL_PATH
from claude_lens.history import History
from claude_lens.ui.preferences import PreferencesDialog
from claude_lens.latex import renderer_available
from claude_lens.ui.widgets import AssistantMessage, MathBlock, PermissionCard
from gi.repository import Adw, Gio, GdkPixbuf, GLib, Gtk

HERE = Path(__file__).resolve().parent
MISSING = '00000000-0000-0000-0000-000000000000'
TMP = Path(tempfile.mkdtemp(prefix='claude-lens-ui-'))
SCREENSHOTS = os.environ.get('SCREENSHOTS')
os.environ['CLAUDE_LENS_CLAUDE'] = str(HERE / 'fake_claude.py')
os.environ['FAKE_CLAUDE_LOG'] = str(TMP / 'argv.log')

SHOT = TMP / 'shot.png'
pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 900, 420)
pixbuf.fill(0xf6f5f4ff)
pixbuf.savev(str(SHOT), 'png', [], [])

failures = []


def check(condition, message):
    print(('  ✓ ' if condition else '  ✗ ') + message)
    if not condition:
        failures.append(message)


def render(widget, name):
    if not SCREENSHOTS:
        return
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(widget).snapshot(snapshot, widget.get_width(), widget.get_height())
    node = snapshot.to_node()
    if node is None:  # todavía sin dibujar
        print(f'  (sin captura {name})')
        return
    texture = widget.get_native().get_renderer().render_texture(node, None)
    texture.save_to_png(str(Path(SCREENSHOTS) / name))


def last_argv():
    import json
    return json.loads((TMP / 'argv.log').read_text().splitlines()[-1])


def items(win, kind):
    return [i for i in win.conversation.items if i['kind'] == kind]


class FakeShell:
    """La extensión de GNOME Shell, en su versión de prueba: cuenta los Capture()."""

    XML = f'<node><interface name="{SHELL_IFACE}"><method name="Capture"/></interface></node>'

    def __init__(self, bus):
        self.calls = 0
        info = Gio.DBusNodeInfo.new_for_xml(self.XML).interfaces[0]
        bus.register_object(SHELL_PATH, info, self._call, None, None)
        Gio.bus_own_name_on_connection(bus, SHELL_BUS, Gio.BusNameOwnerFlags.NONE, None, None)

    def _call(self, _conn, _sender, _path, _iface, _method, _params, invocation):
        self.calls += 1
        invocation.return_value(None)


# Cada paso devuelve True cuando terminó; el runner espera a que la ventana no esté ocupada.
def step_capture(app, win):
    print('Captura adjunta y respuesta')
    render(win, 'vacio.png')
    win.add_attachment(str(SHOT), 'Firefox — Error 502')


def step_send(app, win):
    render(win, 'adjunto.png')
    check(win.composer._placeholder.get_label() == win.composer.PLACEHOLDER_SHOT,
          'con una captura adjunta, la redacción pregunta por la captura')
    win.send('¿Qué es esto?')
    check(win.chat._thinking.get_visible(), 'mientras espera, el chat muestra «Pensando…»')


def step_capture_done(app, win):
    conv = win.conversation
    [user] = items(win, 'user')
    check(items(win, 'assistant')[-1]['text'] == 'eco (1 imágenes): [Captura de pantalla de «Firefox — Error 502»] ¿Qué es esto?',
          'Claude recibió la imagen y el origen de la captura')
    check((conv.media_dir / user['images'][0]['file']).exists(), 'la captura quedó guardada en el historial')
    check(conv.title == '¿Qué es esto?' and conv.session_id, 'título y sesión de Claude Code guardados')
    check(len(win.history_panel) == 1, 'aparece en el panel de historial')
    check(not win.chat._thinking.get_visible() and not win._title.get_subtitle(),
          'al terminar no queda ningún indicador')
    win.send('PERMISO')


def step_permission(app, win):
    cards = [w for w in win.chat.children() if isinstance(w, PermissionCard) and w.pending]
    if not cards:
        return False  # todavía no llegó el pedido
    render(win, 'permiso.png')
    cards[0].allow_button.emit('clicked')
    return True


def step_permission_done(app, win):
    print('Permiso')
    check(items(win, 'assistant')[-1]['text'] == 'permitido', 'Claude recibió el permiso')
    check(items(win, 'permission')[-1]['verdict'] == 'Permitido', 'el veredicto quedó guardado')
    check(items(win, 'tool')[-1].get('output') == 'hecho', 'el resultado de la herramienta quedó guardado')
    app.first = win.conversation
    print('Conversación nueva')
    win.new_conversation()
    check(win.chat.get_visible_child_name() == 'empty', 'la vista queda vacía')
    win.send('segunda')


def step_reopen(app, win):
    check(len(win.history_panel) == 2, 'hay dos conversaciones en el historial')
    app.second = win.conversation
    print('Reabrir')
    win.open_conversation(app.first)
    check(len(list(win.chat.children())) >= len(app.first.items) - 1, 'se muestran los mensajes guardados')
    win.send('tercera')


def step_reopen_done(app, win):
    argv = last_argv()
    check('--resume' in argv and argv[argv.index('--resume') + 1] == app.first.session_id,
          'retomó la sesión de Claude Code con --resume')
    print('Sesión perdida')
    app.second.session_id = MISSING
    win.open_conversation(app.second)
    win.send('cuarta')


def step_lost_done(app, win):
    reply = items(win, 'assistant')[-1]['text']
    check(items(win, 'note')[-1]['text'].startswith('No encontré la sesión'), 'avisó que la sesión se perdió')
    check('Contexto:' in reply and 'segunda' in reply and 'cuarta' in reply,
          'siguió con la transcripción y el mensaje nuevo')
    check(win.conversation.session_id not in (None, MISSING), 'guardó la sesión nueva')
    print('Recargar del disco')
    loaded = History(app.history_dir).load_all()
    check([c.id for c in loaded] == [app.second.id, app.first.id], 'las dos, la más reciente primero')
    check(loaded[1].items == app.first.items, 'con todos sus elementos')
    render(win, 'chat.png')
    win.set_default_size(900, 720)


def step_wide(app, win):
    render(win, 'historial.png')
    print('Preferencias')
    app.prefs = PreferencesDialog(win)
    app.prefs.present(win)


def step_preferences(app, win):
    render(app.prefs, 'preferencias.png')
    app.prefs._set('model', 'haiku')
    app.prefs._set_tools(['Bash'], True)
    app.prefs.close()


def step_preferences_done(app, win):
    import json
    saved = json.loads(Path(app.config_path).read_text())
    check(saved['model'] == 'haiku' and 'Bash' in saved['auto_allow'], 'se guardó config.json')
    win.send('quinta')


def step_preferences_applied(app, win):
    argv = last_argv()
    check(argv[argv.index('--model') + 1] == 'haiku', 'la sesión se reinició con el modelo nuevo')
    check(argv[argv.index('--resume') + 1] == win.conversation.session_id, 'en la misma conversación')
    print('Captura pedida desde la app')
    app.shell = FakeShell(app.get_dbus_connection())
    app.capture()


def step_capture_request(app, win):
    if not app.shell.calls:
        return False
    check(not win.get_visible(), 'la ventana se ocultó para capturar')
    check(app.shell.calls == 1, 'le pidió la captura a la extensión por D-Bus')
    print('Fórmulas LaTeX')
    app.present()
    win.new_conversation()
    win.set_default_size(500, 720)
    win.send('DECÍ:La velocidad media es:\n'
             '$$v_{med} = \\frac{\\Delta x}{\\Delta t} = \\frac{x_f - x_i}{t_f - t_i}$$\n'
             'donde $x_f$ y $x_i$ son las posiciones final e inicial. Por ejemplo:\n'
             '$$v_{med} = \\frac{1000\\ \\text{m}}{5.90\\ \\text{s}} \\approx 169\\ \\text{m/s}$$')
    return True


def math_blocks(win):
    return [block for message in win.chat.children() if isinstance(message, AssistantMessage)
            for block in message._content if isinstance(block, MathBlock)]


def step_math(app, win):
    blocks = math_blocks(win)
    check(len(blocks) == 2, 'las fórmulas en bloque se muestran aparte')
    if renderer_available():
        check(blocks and all(b.rendered for b in blocks), 'y se dibujan como imagen (matplotlib)')


def step_math_shot(app, win):
    blocks = math_blocks(win)
    style = Adw.StyleManager.get_default()
    app.was_dark = style.get_dark()
    render(win, f'formula-{"oscuro" if app.was_dark else "claro"}.png')
    app.first_image = blocks[0]._lines.get_first_child() if blocks else None
    # Pasar al tema contrario del que haya (el headless toma la preferencia del sistema).
    style.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT if app.was_dark else Adw.ColorScheme.FORCE_DARK)


def step_math_theme(app, win):
    block = math_blocks(win)[0]
    check(block._lines.get_first_child() is not app.first_image,
          'se vuelve a dibujar al cambiar entre modo claro y oscuro')
    render(win, f'formula-{"claro" if app.was_dark else "oscuro"}.png')
    print('Cierre por inactividad')
    win.config['idle_minutes'] = 0.005  # 300 ms
    win.send('antes de la pausa')


def step_idle(app, win):
    if win.session.running():
        return False  # todavía no se cerró
    check(not items(win, 'error') and not items(win, 'note'), 'se cerró sin mostrar errores ni avisos')
    check(not win.busy and not win._title.get_subtitle(), 'la ventana sigue lista')
    app.idle_session = win.conversation.session_id
    win.send('HISTORIA')
    return True


def step_idle_resumed(app, win):
    argv = last_argv()
    check(argv[argv.index('--resume') + 1] == app.idle_session, 'el mensaje siguiente retomó la sesión')
    check(items(win, 'assistant')[-1]['text'].endswith('antes de la pausa'), 'con el contexto anterior')


STEPS = [step_capture, step_send, step_capture_done, step_permission, step_permission_done, step_reopen,
         step_reopen_done, step_lost_done, step_wide, step_preferences, step_preferences_done,
         step_preferences_applied, step_capture_request, step_math, step_math_shot, step_math_theme,
         step_idle, step_idle_resumed]


def runner(app):
    win = app.window
    if win.busy and STEPS[0] is not step_permission:
        return GLib.SOURCE_CONTINUE
    try:
        if STEPS[0](app, win) is False:
            return GLib.SOURCE_CONTINUE
    except Exception:  # noqa: BLE001 - informar y terminar la prueba
        traceback.print_exc()
        failures.append(STEPS[0].__name__)
        STEPS.clear()
    else:
        STEPS.pop(0)
    if not STEPS:
        win.session.stop()
        app.quit()
        return GLib.SOURCE_REMOVE
    return GLib.SOURCE_CONTINUE


def main():
    app = LensApp(config_path=TMP / 'config.json', history_dir=TMP / 'history', prestart=False)
    app.connect('startup', lambda a: GLib.timeout_add(1000, lambda: GLib.timeout_add(300, runner, a) and False))

    def give_up():
        failures.append(f'se colgó en {STEPS[0].__name__ if STEPS else "?"}')
        app.quit()
    GLib.timeout_add_seconds(60, give_up)
    app.run(['claude-lens', '--show'])
    print(f'\n{"FALLÓ: " + ", ".join(failures) if failures else "Todo OK"}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
