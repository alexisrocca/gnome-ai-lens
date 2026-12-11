"""Integration test: the real app in a headless compositor, with the fake claude.

Run by tests/run_ui_check.sh (mutter --headless and a private D-Bus); it does not
touch the user's configuration or history. With SCREENSHOTS=<dir> it saves screenshots.

Covers: attached capture → stored reply → permission → new conversation →
reopen (--resume) → lost session (transcript) → reload from disk →
preferences → context, usage limits and effort → capture request over D-Bus →
window picker to a mock extension → formulas →
idle timeout and --resume → ChatGPT → grouped steps, composer and a small window →
charts and images in a reply → reasoning, task list, diff, tool image, table and code →
retry → queued message and permission keys → search → model menu → long conversation
loaded on demand and smooth scrolling → the immersive view (the chat shortcut), its
start page, compact status bar and aligned edges.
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
from gnome_ai_lens.ui.chat_view import widget_for_item
from gnome_ai_lens.ui.preferences import PreferencesDialog
from gnome_ai_lens.ui.widgets import (
    AssistantMessage,
    ChartBlock,
    ChatNotice,
    ImageBlock,
    MathBlock,
    PermissionCard,
    StepGroup,
    TableBlock,
    TaskList,
    ThinkingBlock,
)
from gnome_ai_lens.ui.widgets.common import GtkSource, HighlightedCode

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Graphene, Gtk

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


def render(widget, name, background=None):
    if not SCREENSHOTS:
        return
    snapshot = Gtk.Snapshot()
    if background:  # widgets drawn on a transparent window
        rect = Graphene.Rect().init(0, 0, widget.get_width(), widget.get_height())
        snapshot.append_color(background, rect)
    Gtk.WidgetPaintable.new(widget).snapshot(snapshot, widget.get_width(), widget.get_height())
    node = snapshot.to_node()
    if node is None:  # not drawn yet
        print(f'  (no screenshot {name})')
        return
    texture = widget.get_native().get_renderer().render_texture(node, None)
    texture.save_to_png(str(Path(SCREENSHOTS) / name))


def check_fits(win, what):
    """Nothing in the chat may ask for more width than the narrowest window has: the
    breakpoint container would cut it off instead of shrinking it."""
    from gnome_ai_lens.ui.window import MIN_WIDTH
    column = MIN_WIDTH - 32  # the chat column's margins
    wide = [(type(child).__name__, child.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
            for child in win.chat.children()]
    wide = [(name, width) for name, width in wide if width > column]
    for name, width in [('composer', win.composer.measure(Gtk.Orientation.HORIZONTAL, -1)[0]),
                        ('status bar', win.status_bar.measure(Gtk.Orientation.HORIZONTAL, -1)[0])]:
        compact = name != 'status bar' or win.status_bar.compact
        if compact and width > MIN_WIDTH:
            wide.append((name, width))
    check(not wide, f'{what} fits in a {MIN_WIDTH} px window' + (f': {wide}' if wide else ''))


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
    check_fits(win, 'a message with a capture')
    win.send('PERMISSION')


def step_permission(app, win):
    cards = [w for w in win.chat.children() if isinstance(w, PermissionCard) and w.pending]
    if not cards:
        return False  # the request has not arrived yet
    render(win, 'permiso.png')
    check_fits(win, 'a permission request')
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
    from gnome_ai_lens.desktop.shortcuts import extension_settings
    settings = extension_settings()  # the installed extension's, if any: only read
    if settings and settings.props.settings_schema.has_key('hot-corner-position'):
        names = [item.get_string() for item in app.prefs._corner_combo.get_model()]
        shown = names[app.prefs._corner_combo.get_selected()]
        expected = ({'bottom-right': 'Inferior derecha', 'top-right': 'Superior derecha',
                     'bottom-left': 'Inferior izquierda'}[settings.get_string('hot-corner-position')]
                    if settings.get_boolean('hot-corner') else 'Desactivada')
        check(shown == expected and len(names) == 4,
              'the active corner (three of them, or none) is chosen in Preferences')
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
    check(bar._context_label.get_label().endswith('%'), 'the context usage is shown')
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
    check(bar._provider_button.get_label() == 'Claude · Haiku',
          f'reopening a Claude conversation switches back: {bar._provider_button.get_label()}')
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
    check(composer.sent_messages()[-1] == 'STEPS', 'the messages sent are listed')
    composer.sent_messages = lambda: ['primero\nen dos líneas', 'STEPS']
    composer._on_key(None, Gdk.KEY_Up, 0, 0)
    check(composer.text == 'STEPS', '↑ brings back the last message')
    check(composer._send.get_sensitive(), 'with text, send is enabled')
    composer._on_key(None, Gdk.KEY_Up, 0, 0)
    check(composer.text == 'primero\nen dos líneas', 'and ↑ again the one before')
    moved = composer._on_key(None, Gdk.KEY_Up, 0, 0)
    check(not moved, '↑ first moves inside a message of two lines')
    buffer = composer.input_view.get_buffer()
    buffer.place_cursor(buffer.get_start_iter())
    composer._on_key(None, Gdk.KEY_Up, 0, 0)
    check(composer.text.startswith('primero'), 'there is nothing before the first one')
    check(not composer._on_key(None, Gdk.KEY_Down, 0, 0), '↓ from its first line moves inside it')
    buffer.place_cursor(buffer.get_end_iter())
    composer._on_key(None, Gdk.KEY_Down, 0, 0)
    check(composer.text == 'STEPS', '↓ from its last line goes to the next one')
    composer._on_key(None, Gdk.KEY_Down, 0, 0)
    check(composer.text == '', '↓ past the last message leaves the box empty')
    composer.sent_messages = win.sent_messages
    win.activate_action('win.edit-message', GLib.Variant('s', 'corregido'))
    check(composer.text == 'corregido', '"Editar" puts a message back in the composer')
    composer.take()
    check(not buffer.get_can_undo(), 'what was sent does not come back with Ctrl+Z')

    composer.set_text('/')
    check(composer.commands_visible and len(composer.command_names) >= 8,
          f'"/" lists the commands: {composer.command_names}')
    composer.set_text('/tra')
    check(composer.command_names[0] == 'traducir', f'"/tra" puts /traducir first: {composer.command_names}')
    composer._on_key(None, Gdk.KEY_Return, 0, 0)
    check(composer.text.startswith('Traducí') and not composer.commands_visible,
          'Enter puts its request in the box')
    composer.set_text('/zzz')
    check(not composer.commands_visible, 'nothing matches: no list')
    composer.set_text('/e')
    composer._on_key(None, Gdk.KEY_Down, 0, 0)
    second = composer.command_names[1]
    composer._on_key(None, Gdk.KEY_Escape, 0, 0)
    check(not composer.commands_visible and composer.text == '/e', 'Esc closes the list')
    composer.set_text('/busc')
    composer._on_key(None, Gdk.KEY_Tab, 0, 0)
    check(win._search_bar.get_search_mode() and composer.text == '',
          f'/buscar runs its action (↓ had moved to /{second})')
    win.close_search()

    composer.paste_text('hola ')
    check(composer.text == 'hola ', 'short pasted text goes in the box')
    composer.paste_text('\n'.join(f'línea {n}' for n in range(60)))
    [pasted] = composer.attachments
    check(composer.text == 'hola ' and pasted.source == 'Texto pegado · 60 líneas',
          f'long pasted text becomes an attachment: {pasted.source}')
    from gnome_ai_lens.ui.window import types_text
    check(types_text(Gdk.KEY_a, 0) and not types_text(Gdk.KEY_space, 0)
          and not types_text(Gdk.KEY_a, Gdk.ModifierType.CONTROL_MASK)
          and not types_text(Gdk.KEY_Return, 0), 'letters typed elsewhere count, not shortcuts')
    check(win.redirects_typing(Gtk.Button()) and not win.redirects_typing(composer.input_view)
          and not win.redirects_typing(win._search_entry.get_delegate()),
          'they go to the composer from the chat, not from a text field')
    print('Add menu')
    actions = list(composer._add.get_parent())
    check(actions == [composer._add, composer._capture, composer._hint, composer._send],
          'under the text: add, mark a zone, the commands hint and send')
    composer.set_text('')
    check(composer._hint.get_child_visible() or composer.has_attachments,
          'with the box empty, the hint says / shows the commands')
    composer.set_text('x')
    check(not composer._hint.get_child_visible(), 'and goes away while typing')
    composer.set_text('')
    check(list(composer.add_items) == ['zone', 'window', 'files'],
          'the add menu offers a zone, a window and files')
    composer._add.popup()
    app.add_menu = composer._add_menu
    composer.add_items['window'].emit('clicked')
    app.composer_steps = 0


def step_add_menu(app, win):
    composer = win.composer
    if not win.window_picker.get_visible():
        return False  # it opens once the menu has closed
    check(not composer._add_menu.get_visible() and win.window_picker.get_parent() is composer._row,
          '"Una ventana o la pantalla…" closes the menu and opens the window list')
    win.window_picker.popdown()
    composer._add.popup()
    composer.set_text('/')
    return True


def step_composer_shot(app, win):
    composer = win.composer
    app.composer_steps += 1
    if app.composer_steps < 3:
        return False  # let the popover be laid out
    if app.composer_steps == 3:
        render(composer._add_menu, 'agregar.png')
        composer._add.popdown()
        render(composer._command_popover, 'comandos.png')
        composer.set_text('Una pregutna larga que ocupa más de una línea para ver cómo crece '
                          'la caja de texto\ny una segunda línea')
        return False
    if app.composer_steps < 6:
        return False
    render(win, 'composer.png')
    composer.take()
    app.typed = 0
    return True


TYPED = 'que cambio le harias a gnome si tuvieras que hacerle una feature o improvement?'


def step_typing(app, win):
    """Typing, the text box grows with the text: never scrolled nor cut while it fits."""
    composer = win.composer
    buffer = composer.input_view.get_buffer()
    if app.typed < len(TYPED):
        buffer.insert_at_cursor(TYPED[app.typed:app.typed + 4], -1)
        app.typed += 4
        return False
    app.typed += 1
    if app.typed < len(TYPED) + 4:
        return False
    scroller, view = composer.input_scroller, composer.input_view
    adj = scroller.get_vadjustment()
    print(f'  (text box {scroller.get_height()} px, text {view.get_height()} px, '
          f'scrolled {adj.get_value():.0f}, page {adj.get_page_size():.0f}/{adj.get_upper():.0f})')
    check(adj.get_value() == 0 and adj.get_upper() <= adj.get_page_size(),
          'the typed text fits: the box is not scrolled nor cut')
    render(win, 'escribiendo.png')
    composer.take()
    print('Small window')
    win.set_default_size(360, 420)
    return True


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
    check_fits(win, 'a chart and images')
    chart._switch()
    check(chart._views.get_visible_child_name() == 'data', 'the chart opens as a table')
    return True


def step_rich(app, win):
    print('Reasoning, tasks, diffs, tool images, tables and code')
    win.set_provider('claude')  # the fake claude knows these commands
    win.new_conversation()
    win.send('THINK')


def step_rich_todo(app, win):
    [thinking] = [w for w in win.chat.children() if isinstance(w, ThinkingBlock)]
    check(thinking.finished and not thinking.expanded, 'the reasoning is folded under one line')
    check(thinking._title.get_label().startswith('Razonó ') and not thinking._preview.get_visible(),
          f'saying only how long it took: {thinking._title.get_label()}')
    check(thinking._header.get_tooltip_text() == 'First I look at the screen.',
          'its first line in the tooltip')
    stored = next(i for i in win.conversation.items if i['kind'] == 'thinking')
    again = widget_for_item(stored, win.conversation.media_dir)
    check(again._title.get_label() == thinking._title.get_label(),
          'reopened, it still says how long it took')
    thinking.toggle()
    win.send('TODO')


def step_rich_edit(app, win):
    [tasks] = [w for w in win.chat.children() if isinstance(w, TaskList)]
    check([state for _t, state in tasks.items] == ['completed', 'in_progress', 'pending'],
          'the task list shows each state')
    check(tasks.expanded, 'the latest task list is open')
    win.send('EDIT')


def step_rich_picture(app, win):
    step = [w for w in win.chat.children() if isinstance(w, StepGroup)][-1].steps[-1]
    check(step.name == 'Edit' and step._body.get_first_child().has_css_class('diff-block'),
          'an edit shows its diff')
    step.toggle()
    win.send('PICTURE')


def step_rich_table(app, win):
    render(win, 'pasos-ricos.png')
    step = [w for w in win.chat.children() if isinstance(w, StepGroup)][-1].steps[-1]
    pictures = [c for c in step._body if isinstance(c, Gtk.Button)]
    check(step.name == 'Read' and len(pictures) == 1, 'an image returned by a tool is shown')
    win.send('SAY:Resumen:\n| Servicio | Estado |\n|:--|:-:|\n| nginx | **caído** |\n| db | ok |\n'
             '```python\ndef hola():\n    return 1\n```')


def step_rich_done(app, win):
    [table] = blocks_of(win, TableBlock)
    check((table.columns, table.rows) == (2, 2), 'a Markdown table is a table')
    code = [b for b in blocks_of(win, Gtk.Box) if b.has_css_class('code-block')]
    if GtkSource is not None:
        check(code and isinstance(code[-1].get_last_child(), HighlightedCode),
              'code is highlighted (GtkSourceView)')
    render(win, 'enriquecido.png')
    check_fits(win, 'reasoning, tasks, a diff, a table and code')
    print('Retry')
    win.send('FLAKY')


def step_retry(app, win):
    notices = [w for w in win.chat.children() if isinstance(w, ChatNotice)]
    check(notices and notices[-1].has_css_class('chat-error'), 'the failure is shown as an error')
    render(win, 'error.png')
    win.activate_action('win.retry', None)
    return True


def step_retry_done(app, win):
    check(items(win, 'assistant')[-1]['text'] == 'recovered', '"Reintentar" sent the message again')
    print('Queued message and permission keys')
    win.send('PERMISSION')


def step_queue(app, win):
    cards = [w for w in win.chat.children() if isinstance(w, PermissionCard) and w.pending]
    if not cards:
        return False
    win.composer.set_text('después')
    win.composer.emit('submit', '')
    check(win.composer.queued_visible and win._queued[0] == 'después',
          'a message written while busy waits in a queue')
    render(win, 'cola.png')
    win.composer.emit('empty-enter')
    check(not cards[0].pending, 'Enter with nothing written allows the request')
    return True


def step_queue_done(app, win):
    if items(win, 'user')[-1]['text'] != 'después':
        return False  # the queued message has not gone yet
    check(not win.composer.queued_visible, 'the queued message went when the reply ended')
    print('Search')
    win.activate_action('win.search', None)
    win._search_entry.set_text('recovered')
    return True


def step_search(app, win):
    current, total = win.chat.match_position
    if not total:
        return False  # search-changed is delayed
    check(total >= 1 and win._search_count.get_label() == f'{current} de {total}',
          f'the search finds the message: {win._search_count.get_label()}')
    check(win.chat._matches[win.chat._match].has_css_class('search-current'), 'and marks it')
    render(win, 'busqueda.png')
    win._on_escape()
    check(not win._search_bar.get_search_mode(), 'Esc closes the search first')
    print('Model menu')
    win.status_bar.activate_action('status.model', GLib.Variant('s', 'sonnet'))
    return True


def step_model(app, win):
    import json
    check(json.loads(Path(app.config_path).read_text())['model'] == 'sonnet', 'the model was saved')
    check(win.status_bar._provider_button.get_label() == 'Claude · Sonnet', 'and shown next to Claude')
    win.send('con sonnet')


def step_model_done(app, win):
    argv = last_argv()
    check(argv[argv.index('--model') + 1] == 'sonnet', 'Claude Code restarted with that model')
    print('Long conversation')
    conv = win.history.new('claude')
    conv.title = 'Larga'
    conv.items = [{'kind': 'user' if i % 2 == 0 else 'assistant', 'text': f'mensaje {i}', 'images': []}
                  for i in range(150)]
    conv.save()
    app.long = conv
    win.open_conversation(conv)


def step_long(app, win):
    shown = len(list(win.chat.children()))
    check(shown < 150 and win.chat.has_older, f'it opens with its latest items ({shown} of 150)')
    win.chat.scroll_to(0)
    check(win.chat.animating, 'scrolling is animated')
    return True


def step_long_top(app, win):
    if win.chat.animating or win.chat.has_older and len(list(win.chat.children())) <= 60:
        return False  # still scrolling, or the older items are on their way
    check(len(list(win.chat.children())) > 60, 'older items appear when scrolling up')
    win.chat.scroll_to_end()
    return True


def step_long_end(app, win):
    if win.chat.animating:
        return False
    adj = win.chat._adj
    check(adj.get_value() + adj.get_page_size() >= adj.get_upper() - 1, 'and it goes back to the end')
    render(win, 'larga.png')
    return True


IMMERSIVE_SAY = ('SAY:Desde la vista inmersiva se usa **todo** el chat:\n\n'
                 '```python\nprint("hola")\n```\n\nY sigue la conversación.')


def step_immersive_open(app, win):
    print('Immersive view')
    style = Adw.StyleManager.get_default()
    app.scheme = style.get_color_scheme()
    style.set_color_scheme(Adw.ColorScheme.FORCE_DARK)  # its screenshots as usually seen
    win.open_conversation(app.first)
    win.set_visible(False)
    app.toggle_immersive()
    check(win.chat.last().has_css_class('pop-0') and not win.chat.last().has_css_class('pop-now'),
          'its bubbles come in behind it, from the latest one up')
    check(win.composer.has_css_class('enter-composer') and win.header.has_css_class('enter-header'),
          'and so do the composer and the header')
    check(app.immersive._shade.has_css_class('shade-in'), 'the shade fades in where it is')
    return True


def step_immersive_shown(app, win):
    from gnome_ai_lens.ui.immersive import IMMERSIVE_TITLE
    view = app.immersive
    app.immersive_ticks = getattr(app, 'immersive_ticks', 0) + view.get_mapped()
    if app.immersive_ticks < 3:
        return False  # still sliding in
    check(view.get_title() == IMMERSIVE_TITLE, 'the shortcut opens the immersive view, found by its title')
    check(win.chat.get_root() is view and win.composer.get_root() is view
          and win.status_bar.get_root() is view, 'with the whole chat in it')
    check(win.conversation is app.first, 'continuing the conversation closed a moment ago')
    check(view.get_focus() is win.composer.input_view, 'with the text box focused')
    adj = win.chat._adj
    check(not win.chat.animating and adj.get_value() + adj.get_page_size() >= adj.get_upper() - 1,
          'at the end of the conversation, with no scrolling to be seen')
    check(view.activate_action('win.search', None) and win._search_bar.get_search_mode(),
          "the window's actions work from it")
    win.close_search()
    from gnome_ai_lens.ui.immersive import drags_window
    check(drags_window(win._title) and not drags_window(win._sidebar_button),
          'its header does not drag the window, its buttons still work')
    check(win._header.get_decoration_layout() == '' and not win._menu_button.get_visible()
          and win._to_window.get_visible(),
          'its header has no close button nor menu, only the way back to the window')
    check(win._split.get_sidebar_position() == Gtk.PackType.END
          and win._sidebar_button.compute_point(view, Graphene.Point())[1].x > view.get_width() / 2,
          'the history and its button are on the right')
    check(not win._title.get_visible() and win._immersive_title.get_visible()
          and win._immersive_title.get_label() == win.conversation.title,
          'its title is on the left, in the chat\'s column')
    bar = win.status_bar
    sections = [bar._provider_button.get_menu_model().get_item_attribute_value(
        i, 'label', None) for i in range(bar._provider_button.get_menu_model().get_n_items())]
    check(not bar._effort_button.get_visible() and 'Esfuerzo' in [x and x.get_string() for x in sections]
          and bar._close_hint.get_visible(),
          f'one selector for agent, model and effort ({bar._provider_button.get_label()}), '
          'and how to close it')
    check(not bar._context_label.get_visible(), 'the usage in numbers only near a limit')
    def edges(widget):
        bounds = widget.compute_bounds(view)[1]
        return round(bounds.get_x()), round(bounds.get_x() + bounds.get_width())

    lined = {name: edges(widget) for name, widget in [
        ('composer', win.composer._row), ('messages', win.chat._messages),
        ('status', win.status_bar)]}
    lined['header'] = (edges(win._immersive_title)[0], edges(win._to_window)[1])
    check(len(set(lined.values())) == 1, f'header, bubbles, composer and status bar line up: {lined}')
    check(win.chat._fade.enabled and win.chat._to_end.has_css_class('to-end-pill'),
          'the content fades at the edges; the way to the end is a pill at the side')
    win.toggle_history()
    check(win._split.get_show_sidebar() and win.history_panel.first_rows(1)
          and win.history_panel.first_rows(1)[0].has_css_class('pop'), 'and it pops its conversations in')
    check(win.history_panel.header.get_decoration_layout() == '',
          'its header has no window buttons')
    win.toggle_history()
    win.open_conversation(app.second)
    check(win.chat.get_transition_type() == Gtk.StackTransitionType.NONE
          and win.chat.last().has_css_class('pop-now'),
          'a conversation opened there replaces the shown one at once, popping its bubbles in')
    win.open_conversation(app.first)
    wide = Gtk.Picture(paintable=Gdk.Texture.new_from_filename(str(SHOT)), can_shrink=True,
                       width_request=10)
    win.chat._messages.append(wide)  # its natural width: 900 px
    app.immersive_wide = wide
    return True


def step_immersive_wide(app, win):
    from gnome_ai_lens.ui.immersive import CONTENT_WIDTH
    view = app.immersive
    width = view._slot.get_width()
    win.chat._messages.remove(app.immersive_wide)
    check(width == CONTENT_WIDTH, f'the chat keeps its width, wide content and all ({width} px)')
    check(win._new_button.compute_point(view, Graphene.Point())[1].x > view.get_width() / 2,
          'the new conversation button is on the right too')
    check(view.has_css_class('frosted') and not view.has_css_class('shade'),
          'it is a frosted panel by default')
    prefs = PreferencesDialog(win)
    prefs._style_row.set_selected(1)
    check(view.has_css_class('shade') and not view.has_css_class('frosted')
          and win.config['immersive_style'] == 'shade' and not prefs._changed,
          'choosing the shade in Preferences applies it at once, with no restart')
    check(not prefs._opacity_scale.get_ancestor(Adw.ActionRow).get_visible(),
          'the panel opacity is only offered for the frosted panel')
    prefs._style_row.set_selected(0)
    check(view.has_css_class('frosted'), 'and the frosted panel comes back')
    prefs._opacity_scale.set_value(30)
    check(win.config['immersive_opacity'] == 30 and 'rgba(0,0,0,0.3)' in view._opacity.to_string()
          and prefs._opacity_scale.get_ancestor(Adw.ActionRow).get_visible(),
          "its background opacity is adjustable, applied at once")
    prefs._opacity_scale.set_value(58)
    print(f'  (immersive view {view.get_width()}×{view.get_height()})')
    prefs.present(view)
    app.immersive_prefs = prefs
    return True


def descendants(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


def step_immersive_prefs(app, win):
    from gnome_ai_lens.ui.immersive import drags_window
    view, prefs = app.immersive, app.immersive_prefs
    handle = next((w for w in descendants(prefs) if isinstance(w, Gtk.WindowHandle)
                   and w.get_mapped() and w.get_width() > 0), None)
    if handle is None:
        return False  # not shown yet
    ok, point = handle.compute_point(view, Graphene.Point().init(handle.get_width() / 2, 4))
    pins = [c for c in view.observe_controllers() if isinstance(c, Gtk.GestureClick)
            and c.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE]
    check(ok and pins and drags_window(view.pick(point.x, point.y, Gtk.PickFlags.DEFAULT)),
          "a dialog's header shown over it (Preferences) does not drag it either")
    prefs.close()
    win.composer.set_text(IMMERSIVE_SAY)
    win.composer.emit('submit', '')
    return True


def step_immersive_sent(app, win):
    view = app.immersive
    check(view.get_visible() and not win.get_visible() and win.chat.get_root() is view,
          'sending keeps the chat in the immersive view')
    check(items(win, 'user')[-1]['text'] == IMMERSIVE_SAY
          and win.conversation.items[-1]['kind'] == 'assistant', 'and the reply arrives there')
    render(view, 'inmersiva.png', app_backdrop())
    view.close()
    check(view.get_visible() and view.has_css_class('leaving'),
          'closing takes the content away first')
    return True


def step_immersive_closed(app, win):
    view = app.immersive
    if view.get_visible():
        return False  # the content is leaving
    check(not view.has_css_class('leaving'), 'and then it hides (GNOME Shell slides it out)')
    check(win.chat.get_root() is win and not win.get_visible()
          and win._split.get_sidebar_position() == Gtk.PackType.START
          and win.history_panel.header.get_decoration_layout() is None
          and win._header.get_decoration_layout() is None and win._menu_button.get_visible()
          and win.chat.get_transition_type() == Gtk.StackTransitionType.CROSSFADE,
          'then the window gets the chat back, as it was')
    check(win._title.get_visible() and not win._immersive_title.get_visible()
          and win.status_bar._effort_button.get_visible()
          and not win.status_bar._close_hint.get_visible() and not win.chat._fade.enabled
          and win.chat._to_end.has_css_class('circular'),
          'with its own title, status bar and scrolling')
    win.hidden_at -= 31 * 60
    app.toggle_immersive()
    return True


def step_immersive_new(app, win):
    view = app.immersive
    if not view.get_mapped():
        return False
    check(win.conversation is not app.first and not win.conversation.items,
          'long after closing the chat, it opens with a new conversation')
    check(win.chat.get_visible_child_name() == 'start' and win._immersive_title.get_label() == '',
          'with a start page next to the composer, and no title')
    recent = [row.conversation for row in win.chat._recent]
    check(recent[:2] == win.history_panel.recent(2) and app.first in recent,
          f'offering the latest conversations ({len(recent)})')
    render(view, 'inmersiva-vacia.png', app_backdrop())
    Adw.StyleManager.get_default().set_color_scheme(app.scheme)
    app.present()
    check(win.chat.get_visible_child_name() == 'empty',
          'the window keeps its own empty page')
    check(not view.get_visible() and win.get_visible() and win.chat.get_root() is win,
          '"Abrir en una ventana" moves the chat to the window at once')
    check(app.attach_capture(str(SHOT)) == 'window' and win.chat.get_root() is win,
          'a capture from the shortcut goes to the chat already open in its window')
    win.composer.take()
    win.set_visible(False)
    check(app.attach_capture(str(SHOT)) == 'immersive' and view.get_visible()
          and win.chat.get_root() is view and win.composer.has_attachments,
          'and otherwise to the immersive view, attached')
    win.composer.take()
    app.present()
    return True


def app_backdrop():
    backdrop = Gdk.RGBA()
    backdrop.parse('#3a6ea5')
    return backdrop


STEPS = [step_capture, step_send, step_capture_done, step_permission, step_permission_done, step_reopen,
         step_reopen_done, step_lost_done, step_wide, step_preferences, step_preferences_done,
         step_preferences_applied, step_status, step_effort, step_capture_request, step_math,
         step_picker_open, step_picker_listed, step_picker_window, step_picker_screen,
         step_picker_screen_done, step_picker_failure, step_picker_failure_done, step_picker_empty,
         step_math_shot, step_math_theme,
         step_idle, step_idle_resumed, step_codex_permission, step_codex_done,
         step_steps, step_steps_done, step_composer, step_add_menu, step_composer_shot, step_typing,
         step_small,
         step_media, step_media_done,
         step_rich, step_rich_todo, step_rich_edit, step_rich_picture, step_rich_table, step_rich_done,
         step_retry, step_retry_done, step_queue, step_queue_done, step_search, step_model,
         step_model_done, step_long, step_long_top, step_long_end,
         step_immersive_open, step_immersive_shown, step_immersive_wide, step_immersive_prefs,
         step_immersive_sent,
         step_immersive_closed,
         step_immersive_new]


def runner(app):
    win = app.window
    if win.busy and STEPS[0] not in (step_permission, step_codex_permission, step_queue):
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
    GLib.timeout_add_seconds(150, give_up)
    app.run(['gnome-ai-lens', '--show'])
    print(f'\n{"FAILED: " + ", ".join(failures) if failures else "All OK"}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
