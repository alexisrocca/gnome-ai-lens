"""Integration test: the real app in a headless compositor, with the fake claude.

Run by tests/run_ui_check.sh (mutter --headless and a private D-Bus); it does not
touch the user's configuration or history. With SCREENSHOTS=<dir> it saves screenshots.

Covers: attached capture → stored reply → permission → new conversation →
reopen (--resume) → lost session (transcript) → reload from disk →
preferences → context, usage limits and effort → capture request over D-Bus →
window picker to a mock extension → formulas →
idle timeout and --resume → ChatGPT → grouped steps, composer and a small window →
charts and images in a reply.
"""

import os
import sys
import tempfile
import traceback
from pathlib import Path

from gnome_ai_lens.app import LensApp
from gnome_ai_lens.conversation import History
from gnome_ai_lens.desktop.capture import SHELL_BUS, SHELL_IFACE, SHELL_PATH
from gnome_ai_lens.rendering.latex_image import renderer_available
from gnome_ai_lens.ui.preferences import PreferencesDialog
from gnome_ai_lens.ui.widgets import (
    AssistantMessage,
    ChartBlock,
    ImageBlock,
    MathBlock,
    PermissionCard,
    StepGroup,
)

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk

HERE = Path(__file__).resolve().parent
MISSING = '00000000-0000-0000-0000-000000000000'
TMP = Path(tempfile.mkdtemp(prefix='gnome-ai-lens-ui-'))
SCREENSHOTS = os.environ.get('SCREENSHOTS')
os.environ['GNOME_AI_LENS_CLAUDE'] = str(HERE / 'fake_claude.py')
os.environ['FAKE_CLAUDE_LOG'] = str(TMP / 'argv.log')
os.environ['GNOME_AI_LENS_CODEX'] = str(HERE / 'fake_codex.py')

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
    if node is None:  # not drawn yet
        print(f'  (no screenshot {name})')
        return
    texture = widget.get_native().get_renderer().render_texture(node, None)
    texture.save_to_png(str(Path(SCREENSHOTS) / name))


def last_argv():
    import json
    return json.loads((TMP / 'argv.log').read_text().splitlines()[-1])


def items(win, kind):
    return [i for i in win.conversation.items if i['kind'] == kind]


class FakeShell:
    """The GNOME Shell extension, test version: counts Capture() calls and offers two
    open windows (Firefox, id 42, and a text editor, id 7)."""

    XML = f"""<node><interface name="{SHELL_IFACE}">
      <method name="Capture"/>
      <method name="ListWindows"><arg type="a(tsss)" direction="out"/></method>
      <method name="CaptureWindow"><arg type="t" direction="in"/>
        <arg type="s" direction="out"/><arg type="s" direction="out"/></method>
      <method name="CaptureScreen"><arg type="s" direction="out"/></method>
    </interface></node>"""
    WINDOWS = [(42, 'Firefox', 'Error 502 — Mozilla Firefox', 'firefox.desktop'),
               (7, 'Editor de texto', 'notas.txt', '')]

    def __init__(self, bus):
        self.calls = 0
        info = Gio.DBusNodeInfo.new_for_xml(self.XML).interfaces[0]
        bus.register_object(SHELL_PATH, info, self._call, None, None)
        Gio.bus_own_name_on_connection(bus, SHELL_BUS, Gio.BusNameOwnerFlags.NONE, None, None)

    def _call(self, _conn, _sender, _path, _iface, method, params, invocation):
        if method == 'Capture':
            self.calls += 1
            invocation.return_value(None)
        elif method == 'ListWindows':
            invocation.return_value(GLib.Variant('(a(tsss))', (self.WINDOWS,)))
        elif method == 'CaptureWindow' and params.unpack()[0] == 42:
            invocation.return_value(GLib.Variant('(ss)', (str(SHOT), 'Firefox — Error 502')))
        elif method == 'CaptureScreen':
            invocation.return_value(GLib.Variant('(s)', (str(SHOT),)))
        else:
            invocation.return_dbus_error('org.freedesktop.DBus.Error.Failed', 'la ventana ya no está abierta')


# Each step returns True when done; the runner waits until the window is not busy.
def step_capture(app, win):
    print('Attached capture and reply')
    render(win, 'vacio.png')
    win.add_attachment(str(SHOT), 'Firefox — Error 502')


def step_send(app, win):
    render(win, 'adjunto.png')
    check(win.composer._placeholder.get_label() == win.composer.PLACEHOLDER_SHOT,
          'with a capture attached, the composer asks about it')
    win.send('What is this?')
    check(win.chat._thinking.get_visible(), 'while waiting, the chat shows the status inline')


def step_capture_done(app, win):
    conv = win.conversation
    [user] = items(win, 'user')
    expected = 'echo (1 images): [Captura de pantalla de «Firefox — Error 502»] What is this?'
    check(items(win, 'assistant')[-1]['text'] == expected,
          'Claude received the image and its source')
    check((conv.media_dir / user['images'][0]['file']).exists(), 'the capture was stored in the history')
    check(conv.title == 'What is this?' and conv.session_id, 'title and Claude Code session stored')
    check(len(win.history_panel) == 1, 'shown in the history panel')
    check(not win.chat._thinking.get_visible() and not win._title.get_subtitle(),
          'no indicator left after finishing')
    win.send('PERMISSION')


def step_permission(app, win):
    cards = [w for w in win.chat.children() if isinstance(w, PermissionCard) and w.pending]
    if not cards:
        return False  # the request has not arrived yet
    render(win, 'permiso.png')
    cards[0].allow_button.emit('clicked')
    return True


def step_permission_done(app, win):
    print('Permission')
    check(items(win, 'assistant')[-1]['text'] == 'allowed', 'Claude received the permission')
    check(items(win, 'permission')[-1]['verdict'] == 'Permitido', 'the verdict was stored')
    check(items(win, 'tool')[-1].get('output') == 'hecho', 'the tool result was stored')
    app.first = win.conversation
    print('New conversation')
    win.new_conversation()
    check(win.chat.get_visible_child_name() == 'empty', 'the view is empty')
    win.send('second')


def step_reopen(app, win):
    check(len(win.history_panel) == 2, 'two conversations in the history')
    app.second = win.conversation
    print('Reopen')
    win.open_conversation(app.first)
    check(len(list(win.chat.children())) >= len(app.first.items) - 1, 'stored messages are shown')
    win.send('third')


def step_reopen_done(app, win):
    argv = last_argv()
    check('--resume' in argv and argv[argv.index('--resume') + 1] == app.first.session_id,
          'resumed the Claude Code session with --resume')
    print('Lost session')
    app.second.session_id = MISSING
    win.open_conversation(app.second)
    win.send('fourth')


def step_lost_done(app, win):
    reply = items(win, 'assistant')[-1]['text']
    check(items(win, 'note')[-1]['text'].startswith('No encontré la sesión'), 'reported the lost session')
    check('Contexto:' in reply and 'second' in reply and 'fourth' in reply,
          'continued with the transcript and the new message')
    check(win.conversation.session_id not in (None, MISSING), 'stored the new session')
    print('Reload from disk')
    loaded = History(app.history_dir).load_all()
    check([c.id for c in loaded] == [app.second.id, app.first.id], 'both of them, newest first')
    check(loaded[1].items == app.first.items, 'with all their items')
    render(win, 'chat.png')
    win.set_default_size(900, 720)


def step_wide(app, win):
    render(win, 'historial.png')
    print('Preferences')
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
    check(saved['model'] == 'haiku' and 'Bash' in saved['auto_allow'], 'config.json was saved')
    win.send('fifth')


def step_preferences_applied(app, win):
    argv = last_argv()
    check(argv[argv.index('--model') + 1] == 'haiku', 'the session restarted with the new model')
    check(argv[argv.index('--resume') + 1] == win.conversation.session_id, 'in the same conversation')


def step_status(app, win):
    bar = win.status_bar
    if '%' not in bar._context_label.get_label():
        return False  # the context answer has not arrived yet
    print('Context, usage limits and effort')
    check(bar._context_label.get_label().startswith('Contexto '), 'the context usage is shown')
    check(bar._limit_label.get_visible() and '5 h' in bar._limit_label.get_label(),
          'the session usage limit is shown')
    check('Alto' in bar._effort_button.get_child().get_label(), 'the effort in effect is shown')
    bar._usage_button.popup()
    bar.activate_action('status.effort', GLib.Variant('s', 'xhigh'))
    return True


def step_effort(app, win):
    import json
    bar = win.status_bar
    if 'Muy alto' not in bar._effort_label.get_label():
        return False  # not applied yet
    render(bar._usage_button.get_popover(), 'uso.png')
    render(win, 'barra-de-estado.png')
    bar._usage_button.popdown()
    check(json.loads(Path(app.config_path).read_text())['effort'] == 'xhigh',
          'the new effort was applied and saved')
    print('Capture requested from the app')
    app.shell = FakeShell(app.get_dbus_connection())
    app.capture()
    return True


def step_capture_request(app, win):
    if not app.shell.calls:
        return False
    check(not win.get_visible(), 'the window hid itself to capture')
    check(app.shell.calls == 1, 'asked the extension for the capture over D-Bus')
    print('LaTeX formulas')
    app.present()
    win.new_conversation()
    win.set_default_size(500, 720)
    win.send('SAY:The average velocity is:\n'
             '$$v_{avg} = \\frac{\\Delta x}{\\Delta t} = \\frac{x_f - x_i}{t_f - t_i}$$\n'
             'where $x_f$ and $x_i$ are the final and initial positions. For example:\n'
             '$$v_{avg} = \\frac{1000\\ \\text{m}}{5.90\\ \\text{s}} \\approx 169\\ \\text{m/s}$$')
    return True


def math_blocks(win):
    return [block for message in win.chat.children() if isinstance(message, AssistantMessage)
            for block in message._content if isinstance(block, MathBlock)]


def step_math(app, win):
    blocks = math_blocks(win)
    check(len(blocks) == 2, 'display formulas are shown separately')
    if renderer_available():
        check(blocks and all(b.rendered for b in blocks), 'and rendered as images (matplotlib)')


def attachments(win):
    return [(child.path, child.source) for child in win.composer._attachments]


def step_picker_open(app, win):
    print('Window picker')
    win.window_picker.popup()


def step_picker_listed(app, win):
    rows = win.window_picker.rows
    if not rows:
        return False  # the list has not arrived yet
    check([row.value for row in rows] == ['', '42', '7'],
          'offers the whole screen and the open windows, most recent first')
    render(win.window_picker, 'ventanas.png')
    rows[1].activate()
    return True


def step_picker_window(app, win):
    if not attachments(win):
        return False
    check(attachments(win) == [(str(SHOT), 'Firefox — Error 502')],
          'the chosen window is attached, with its app and title')
    check(not win.window_picker.get_visible(), 'the picker closes')
    win.window_picker.popup()
    return True


def step_picker_screen(app, win):
    rows = win.window_picker.rows
    if not rows:
        return False
    rows[0].activate()
    return True


def step_picker_screen_done(app, win):
    if len(attachments(win)) < 2:
        return False
    check(attachments(win)[-1][1] == 'Pantalla completa', 'the whole screen can be attached too')
    win.composer.take()  # leave the composer empty for the next steps
    win.window_picker.popup()
    return True


def step_picker_failure(app, win):
    rows = win.window_picker.rows
    if not rows:
        return False
    app.shell.WINDOWS = []
    win.window_picker.popdown()
    app.attach_window('99')  # a window that closed in the meantime
    return True


def step_picker_failure_done(app, win):
    check(not attachments(win), 'a window that no longer exists is not attached')
    win.window_picker.popup()


def step_picker_empty(app, win):
    rows = win.window_picker.rows
    if not rows:
        return False
    check(len(rows) == 1 and win.window_picker._message.get_visible(),
          'with no other windows, only the whole screen is offered')
    win.window_picker.popdown()
    return True


def step_math_shot(app, win):
    blocks = math_blocks(win)
    style = Adw.StyleManager.get_default()
    app.was_dark = style.get_dark()
    render(win, f'formula-{"oscuro" if app.was_dark else "claro"}.png')
    app.first_image = blocks[0]._lines.get_first_child() if blocks else None
    # Switch to the opposite theme (headless follows the system preference).
    style.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT if app.was_dark else Adw.ColorScheme.FORCE_DARK)


def step_math_theme(app, win):
    block = math_blocks(win)[0]
    check(block._lines.get_first_child() is not app.first_image,
          'redrawn when switching between light and dark')
    render(win, f'formula-{"claro" if app.was_dark else "oscuro"}.png')
    print('Idle timeout')
    win.config['idle_minutes'] = 0.005  # 300 ms
    win.send('before the pause')


def step_idle(app, win):
    if win.controller.session.running():
        return False  # not closed yet
    check(not items(win, 'error') and not items(win, 'note'), 'closed without errors or notes')
    check(not win.busy and not win._title.get_subtitle(), 'the window is still ready')
    app.idle_session = win.conversation.session_id
    win.send('HISTORY')
    return True


def step_idle_resumed(app, win):
    argv = last_argv()
    check(argv[argv.index('--resume') + 1] == app.idle_session, 'the next message resumed the session')
    check(items(win, 'assistant')[-1]['text'].endswith('before the pause'), 'with the previous context')
    print('ChatGPT')
    app.claude_conversation = win.conversation
    win.status_bar.activate_action('status.provider', GLib.Variant('s', 'codex'))
    bar = win.status_bar
    check(win.conversation is not app.claude_conversation, 'choosing ChatGPT began a new conversation')
    check(win.conversation.provider == 'codex', 'the new conversation is with ChatGPT')
    check(bar._provider_button.get_label() == 'ChatGPT', 'the selector shows ChatGPT')
    efforts = bar._effort_button.get_menu_model().get_item_link(0, 'section')
    labels = [efforts.get_item_attribute_value(i, 'label').get_string()
              for i in range(efforts.get_n_items())]
    check(labels[-1] == 'Ultra', f'Codex effort levels: {labels}')
    win.send('PERMISSION')
    return True


def step_codex_permission(app, win):
    cards = [w for w in win.chat.children() if isinstance(w, PermissionCard) and w.pending]
    if not cards:
        return False
    first = cards[0].get_first_child().get_label()
    check(first.startswith('ChatGPT quiere usar'), f'the request names ChatGPT: {first}')
    render(win, 'chatgpt-permiso.png')
    cards[0].allow_button.emit('clicked')
    return True


def step_codex_done(app, win):
    bar = win.status_bar
    if '%' not in bar._context_label.get_label():
        return False  # the context usage has not been reported yet
    check(items(win, 'assistant')[-1]['text'] == 'allowed (accept)', 'ChatGPT received the permission')
    check(items(win, 'tool')[-1].get('output') == 'hecho', 'the command result was stored')
    check('5 h: 10' in bar._limit_label.get_label(), f'ChatGPT limits: {bar._limit_label.get_label()}')
    render(win, 'chatgpt.png')
    import json
    check(json.loads(Path(app.config_path).read_text())['provider'] == 'codex',
          'ChatGPT is remembered for new conversations')
    win.open_conversation(app.claude_conversation)
    check(bar._provider_button.get_label() == 'Claude', 'reopening a Claude conversation switches back')
    check(win.conversation.provider == 'claude', 'with its own agent')
    return True


def step_steps(app, win):
    print('Grouped steps')
    win.send('STEPS')


def step_steps_done(app, win):
    group = [w for w in win.chat.children() if isinstance(w, StepGroup)][-1]
    check(len(group) == 3 and all(step.finished for step in group.steps),
          'consecutive steps are grouped')
    check(group._header.get_visible() and not group.expanded, 'the group starts folded')
    check(group._title.get_label() == '3 pasos' and group._count.get_label() == '1 con error',
          f'its line sums them up: {group._title.get_label()}, {group._count.get_label()}')
    check(group.steps[0].title == 'Leer un archivo', 'steps read as actions')
    group.toggle()
    group.steps[-1].toggle()
    check(group.expanded and group.steps[-1].expanded, 'the group and a step open')
    app.group = group


def step_composer(app, win):
    render(win, 'pasos.png')
    print('Composer')
    composer = win.composer
    check(not composer._send.get_sensitive(), 'with nothing written, send is disabled')
    composer._on_key(None, Gdk.KEY_Up, 0, 0)
    check(composer.text == 'STEPS', '↑ brings back the last message')
    check(composer._send.get_sensitive(), 'with text, send is enabled')
    win.activate_action('win.edit-message', GLib.Variant('s', 'corregido'))
    check(composer.text == 'corregido', '"Editar" puts a message back in the composer')
    composer.take()
    print('Small window')
    win.set_default_size(360, 420)


def step_small(app, win):
    import json
    bar = win.status_bar
    if not bar.compact:
        return False  # not laid out at the new size yet
    width = win.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    check(width <= 360, f'everything fits in 360 px (needs {width})')
    check(not bar._effort_label.get_label().startswith('Esfuerzo'), 'the status bar is compact')
    check(win.composer.input_scroller.get_max_content_height() == win.composer.MAX_HEIGHT_SHORT,
          'in a short window the composer grows less')
    render(win, 'angosta.png')
    win.set_visible(False)
    saved = json.loads(Path(app.config_path).read_text())
    check((saved['window_width'], saved['window_height']) == (360, 420),
          'the size is remembered when the window hides')
    return True


def blocks_of(win, kind):
    return [block for message in win.chat.children() if isinstance(message, AssistantMessage)
            for block in message._content if isinstance(block, kind)]


def step_media(app, win):
    print('Charts and images')
    app.present()
    win.set_default_size(500, 720)
    win.new_conversation()
    win.send('SAY:Así quedó:\n'
             '```chart\n{"type": "bar", "title": "Ventas por mes", "x": ["ene", "feb", "mar"], '
             '"series": [{"name": "2025", "values": [3, 5, 4]}, '
             '{"name": "2026", "values": [4, 6, 7]}]}\n```\n'
             f'![La captura]({SHOT})\n'
             '![Remota](https://example.com/x.png)')


def step_media_done(app, win):
    images = blocks_of(win, ImageBlock)
    if not any(image.loaded for image in images):
        return False  # the local file is still loading
    [chart] = blocks_of(win, ChartBlock)
    check(chart.chart is not None and chart.chart.title == 'Ventas por mes', 'the chart was read')
    from gnome_ai_lens.rendering.chart import renderer_available as charts_available
    if charts_available():
        check(chart.rendered, 'and drawn as an image')
    local, remote = images
    check(local.loaded, 'a local image is shown')
    check(not remote.loaded, 'an image from the internet waits for a click')
    render(win, 'graficos.png')
    chart._switch()
    check(chart._views.get_visible_child_name() == 'data', 'the chart opens as a table')
    return True


STEPS = [step_capture, step_send, step_capture_done, step_permission, step_permission_done, step_reopen,
         step_reopen_done, step_lost_done, step_wide, step_preferences, step_preferences_done,
         step_preferences_applied, step_status, step_effort, step_capture_request, step_math,
         step_picker_open, step_picker_listed, step_picker_window, step_picker_screen,
         step_picker_screen_done, step_picker_failure, step_picker_failure_done, step_picker_empty,
         step_math_shot, step_math_theme,
         step_idle, step_idle_resumed, step_codex_permission, step_codex_done,
         step_steps, step_steps_done, step_composer, step_small, step_media, step_media_done]


def runner(app):
    win = app.window
    if win.busy and STEPS[0] not in (step_permission, step_codex_permission):
        return GLib.SOURCE_CONTINUE
    try:
        if STEPS[0](app, win) is False:
            return GLib.SOURCE_CONTINUE
    except Exception:  # noqa: BLE001 - report and end the test
        traceback.print_exc()
        failures.append(STEPS[0].__name__)
        STEPS.clear()
    else:
        STEPS.pop(0)
    if not STEPS:
        win.controller.session.stop()
        app.quit()
        return GLib.SOURCE_REMOVE
    return GLib.SOURCE_CONTINUE


def main():
    app = LensApp(config_path=TMP / 'config.json', history_dir=TMP / 'history', prestart=False)
    def start_steps(application):
        GLib.timeout_add(1000, lambda: GLib.timeout_add(300, runner, application) and False)

    app.connect('startup', start_steps)

    def give_up():
        failures.append(f'hung at {STEPS[0].__name__ if STEPS else "?"}')
        app.quit()
    GLib.timeout_add_seconds(60, give_up)
    app.run(['gnome-ai-lens', '--show'])
    print(f'\n{"FAILED: " + ", ".join(failures) if failures else "All OK"}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
