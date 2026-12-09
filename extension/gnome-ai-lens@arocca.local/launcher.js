// Launches the gnome-ai-lens app with an activation token so its window can take
// focus (without a token, GNOME only shows a "GNOME AI Lens is ready" notice).
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix';
import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const USER_APP = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'gnome-ai-lens']);
const DESKTOP_ID = 'local.arocca.GnomeAILens.desktop';

// The user install (./install.sh) takes precedence over the system package.
// GNOME Shell usually does not have ~/.local/bin in its PATH.
function appPath() {
    if (GLib.file_test(USER_APP, GLib.FileTest.IS_EXECUTABLE))
        return USER_APP;
    return GLib.find_program_in_path('gnome-ai-lens') ?? '/usr/bin/gnome-ai-lens';
}

function activationToken() {
    try {
        const info = GioUnix.DesktopAppInfo.new(DESKTOP_ID);
        if (!info)
            return null;
        const context = global.create_app_launch_context(global.get_current_time(), -1);
        return context.get_startup_notify_id(info, []);
    } catch (error) {
        console.warn(`GNOME AI Lens: no activation token: ${error.message}`);
        return null;
    }
}

/**
 * Run `gnome-ai-lens` with these arguments. If the app is already running, the new
 * process forwards the arguments to the primary instance and exits.
 *
 * @param {string[]} args
 */
export function launch(args) {
    const app = appPath();
    const launcher = new Gio.SubprocessLauncher({flags: Gio.SubprocessFlags.NONE});
    const token = activationToken();
    if (token) {
        launcher.setenv('XDG_ACTIVATION_TOKEN', token, true);
        launcher.setenv('DESKTOP_STARTUP_ID', token, true);
    }
    try {
        launcher.spawnv([app, ...args]);
    } catch (error) {
        Main.notifyError('GNOME AI Lens', `No se pudo abrir ${app}: ${error.message}`);
    }
}
