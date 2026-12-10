// The app's launcher (its composer alone, opened by the chat shortcut) goes in the
// middle of the screen the user is looking at: a Wayland app cannot place its own
// windows. It is recognized by the app id and the title the app gives it.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const APP_ID = 'local.arocca.GnomeAILens';
const RUNNER_TITLE = 'GNOME AI Lens · Lanzador';

function isRunner(win) {
    return win.get_gtk_application_id() === APP_ID && win.get_title() === RUNNER_TITLE;
}

function center(win) {
    const monitor = global.display.get_current_monitor();
    const area = Main.layoutManager.getWorkAreaForMonitor(monitor);
    const frame = win.get_frame_rect();
    if (win.get_monitor() !== monitor)
        win.move_to_monitor(monitor);
    // Centered, a little above the middle (where the eyes go, like a search box).
    const x = area.x + Math.round((area.width - frame.width) / 2);
    const y = area.y + Math.round((area.height - frame.height) * 0.4);
    win.move_frame(true, x, y);
    win.make_above();
}

/**
 * Center the launcher each time it appears. Returns a function that stops doing it.
 *
 * @returns {Function}
 */
export function placeRunner() {
    const handler = global.display.connect('window-created', (_display, win) => {
        // Once shown: the window manager places new windows when it shows them.
        const shown = win.connect('shown', () => {
            win.disconnect(shown);
            if (isRunner(win))
                center(win);
        });
    });
    return () => global.display.disconnect(handler);
}
