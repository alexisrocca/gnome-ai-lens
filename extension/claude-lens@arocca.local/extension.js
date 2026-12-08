// Claude Lens: marcá una zona de la pantalla y preguntale a Claude.
//
// La extensión hace solo lo que tiene que pasar dentro de GNOME Shell: el
// atajo global, el ícono del panel y la captura de la zona (en Wayland una
// app común no puede capturar la pantalla sin pasar por un diálogo). El chat
// es la app claude-lens, que recibe la captura con `claude-lens --image`.
//
// La app también puede pedir una captura por D-Bus (botón "Marcar zona" de la
// ventana): local.arocca.ClaudeLensShell.Capture().
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
// screenshot.js ya hace Gio._promisify de Shell.Screenshot.screenshot_area.
import {SelectArea} from 'resource:///org/gnome/shell/ui/screenshot.js';

const USER_APP = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'claude-lens']);
const DESKTOP_ID = 'local.arocca.ClaudeLens.desktop';
const BUS_NAME = 'local.arocca.ClaudeLensShell';
const OBJECT_PATH = '/local/arocca/ClaudeLensShell';
const DBUS_IFACE = `
<node>
  <interface name="local.arocca.ClaudeLensShell">
    <method name="Capture"/>
  </interface>
</node>`;
// Un clic sin arrastrar (zona más chica que esto) captura la ventana de abajo.
const CLICK_SIZE = 8;

// La instalación de usuario (./install.sh) gana sobre la del paquete del sistema.
// GNOME Shell no suele tener ~/.local/bin en el PATH.
function appPath() {
    if (GLib.file_test(USER_APP, GLib.FileTest.IS_EXECUTABLE))
        return USER_APP;
    return GLib.find_program_in_path('claude-lens') ?? '/usr/bin/claude-lens';
}

function launch(args) {
    const app = appPath();
    const launcher = new Gio.SubprocessLauncher({flags: Gio.SubprocessFlags.NONE});
    // Con un token de activación la ventana del chat puede tomar el foco;
    // sin él GNOME solo muestra "Claude Lens está listo".
    try {
        const info = GioUnix.DesktopAppInfo.new(DESKTOP_ID);
        if (info) {
            const context = global.create_app_launch_context(global.get_current_time(), -1);
            const token = context.get_startup_notify_id(info, []);
            if (token) {
                launcher.setenv('XDG_ACTIVATION_TOKEN', token, true);
                launcher.setenv('DESKTOP_STARTUP_ID', token, true);
            }
        }
    } catch (error) {
        console.warn(`Claude Lens: sin token de activación: ${error.message}`);
    }
    try {
        launcher.spawnv([app, ...args]);
    } catch (error) {
        Main.notifyError('Claude Lens', `No se pudo abrir ${app}: ${error.message}`);
    }
}

function windowAt(x, y) {
    const workspace = global.workspace_manager.get_active_workspace();
    const actors = global.get_window_actors().slice().reverse(); // de arriba hacia abajo
    for (const actor of actors) {
        const win = actor.meta_window;
        if (!win || win.minimized || !win.showing_on_its_workspace())
            continue;
        if (!win.is_on_all_workspaces() && win.get_workspace() !== workspace)
            continue;
        if (win.get_window_type() === Meta.WindowType.DESKTOP)
            continue;
        const r = win.get_frame_rect();
        if (x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height)
            return win;
    }
    return null;
}

function describeWindow(win) {
    if (!win)
        return '';
    const app = Shell.WindowTracker.get_default().get_window_app(win);
    const appName = app?.get_name() ?? win.get_wm_class() ?? '';
    const title = win.get_title() ?? '';
    if (appName && title && title !== appName)
        return `${appName} — ${title}`;
    return appName || title;
}

function delay(ms) {
    return new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
        resolve();
        return GLib.SOURCE_REMOVE;
    }));
}

const LensButton = GObject.registerClass(
class LensButton extends PanelMenu.Button {
    constructor(extension) {
        super(0.5, 'Claude Lens');
        this.add_child(new St.Icon({
            gicon: Gio.icon_new_for_string(`${extension.path}/icons/claude-lens-symbolic.svg`),
            style_class: 'system-status-icon',
        }));

        const capture = new PopupMenu.PopupMenuItem('Marcar zona de pantalla');
        capture.connect('activate', () => extension.capture());
        this.menu.addMenuItem(capture);

        const chat = new PopupMenu.PopupMenuItem('Abrir chat');
        chat.connect('activate', () => launch(['--show']));
        this.menu.addMenuItem(chat);

        const fresh = new PopupMenu.PopupMenuItem('Nueva conversación');
        fresh.connect('activate', () => launch(['--new']));
        this.menu.addMenuItem(fresh);
    }
});

export default class ClaudeLensExtension extends Extension {
    enable() {
        this._busy = false;
        this._settings = this.getSettings();

        this._button = new LensButton(this);
        Main.panel.addToStatusArea(this.uuid, this._button);

        const modes = Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW;
        Main.wm.addKeybinding('capture-shortcut', this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, modes, () => this.capture());
        Main.wm.addKeybinding('chat-shortcut', this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, modes, () => launch(['--toggle']));

        this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_IFACE, {
            Capture: () => {
                this.capture();
            },
        });
        this._dbus.export(Gio.DBus.session, OBJECT_PATH);
        this._busName = Gio.bus_own_name(Gio.BusType.SESSION, BUS_NAME,
            Gio.BusNameOwnerFlags.NONE, null, null, null);
    }

    disable() {
        Main.wm.removeKeybinding('capture-shortcut');
        Main.wm.removeKeybinding('chat-shortcut');
        if (this._busName) {
            Gio.bus_unown_name(this._busName);
            this._busName = 0;
        }
        this._dbus?.unexport();
        this._dbus = null;
        this._button?.destroy();
        this._button = null;
        this._settings = null;
    }

    async capture() {
        if (this._busy)
            return;
        this._busy = true;
        try {
            if (Main.overview.visible) {
                Main.overview.hide();
                await delay(300);
            }
            const rect = await new SelectArea().selectAsync();
            if (!rect)
                return; // Esc
            let {x, y, width, height} = rect;
            const win = windowAt(x + width / 2, y + height / 2);
            if (width < CLICK_SIZE && height < CLICK_SIZE) {
                if (!win)
                    return;
                ({x, y, width, height} = win.get_frame_rect());
                const right = Math.min(x + width, global.stage.width);
                const bottom = Math.min(y + height, global.stage.height);
                x = Math.max(x, 0);
                y = Math.max(y, 0);
                width = right - x;
                height = bottom - y;
            }
            // Que el recuadro de selección termine de irse antes de capturar.
            await delay(60);

            const dir = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'claude-lens']);
            GLib.mkdir_with_parents(dir, 0o700);
            const stamp = GLib.DateTime.new_now_local().format('%Y%m%d-%H%M%S');
            const path = GLib.build_filenamev([dir, `captura-${stamp}-${GLib.random_int_range(0, 1e6)}.png`]);
            const stream = Gio.File.new_for_path(path).replace(null, false,
                Gio.FileCreateFlags.PRIVATE, null);
            try {
                await new Shell.Screenshot().screenshot_area(x, y, width, height, stream);
            } finally {
                stream.close(null);
            }

            const args = ['--image', path];
            const source = describeWindow(win);
            if (source)
                args.push('--source', source);
            launch(args);
        } catch (error) {
            console.error(`Claude Lens: captura fallida: ${error.message}`);
            Main.notifyError('Claude Lens', `No se pudo capturar: ${error.message}`);
        } finally {
            this._busy = false;
        }
    }
}
