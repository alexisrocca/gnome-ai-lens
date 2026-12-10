// The app's immersive view (the whole chat over a shade, opened by the chat shortcut)
// goes against the right edge of the screen the user is looking at, at its full
// height: a Wayland app cannot place nor size its own windows like that. It is
// recognized by the app id and the title the app gives it.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const APP_ID = 'local.arocca.GnomeAILens';
const IMMERSIVE_TITLE = 'GNOME AI Lens · Vista inmersiva';

function isImmersive(win) {
    return win.get_gtk_application_id() === APP_ID && win.get_title() === IMMERSIVE_TITLE;
}

function dock(win) {
    const monitor = global.display.get_current_monitor();
    if (win.get_monitor() !== monitor)
        win.move_to_monitor(monitor);
    const area = Main.layoutManager.getWorkAreaForMonitor(monitor);
    const width = Math.min(win.get_frame_rect().width, area.width);
    win.move_resize_frame(true, area.x + area.width - width, area.y, width, area.height);
    win.make_above();
}

/**
 * Dock the immersive view each time it appears. Returns a function that stops doing it.
 *
 * @returns {Function}
 */
export function placeImmersive() {
    const handler = global.display.connect('window-created', (_display, win) => {
        // Once shown: the window manager places new windows when it shows them.
        const shown = win.connect('shown', () => {
            win.disconnect(shown);
            if (isImmersive(win))
                dock(win);
        });
    });
    return () => global.display.disconnect(handler);
}
