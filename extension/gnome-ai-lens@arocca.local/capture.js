// Captures an area of the screen with the GNOME Shell selector.
//
// On Wayland a regular app cannot capture the screen without going through a
// dialog, which is why this lives in the extension. SelectArea is not public API:
// it is the same selector used by GNOME's screenshot UI.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
// screenshot.js already calls Gio._promisify on Shell.Screenshot.screenshot_area.
import {SelectArea} from 'resource:///org/gnome/shell/ui/screenshot.js';

// A click without dragging (an area smaller than this) captures the window below.
const CLICK_SIZE = 8;
const OVERVIEW_CLOSE_MS = 300;
const RUBBERBAND_FADE_MS = 60;

function delay(ms) {
    return new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
        resolve();
        return GLib.SOURCE_REMOVE;
    }));
}

function windowAt(x, y) {
    const workspace = global.workspace_manager.get_active_workspace();
    const actors = global.get_window_actors().slice().reverse(); // topmost first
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

// "Firefox — Error 502": the app and window the capture comes from.
export function describeWindow(win) {
    if (!win)
        return '';
    const app = Shell.WindowTracker.get_default().get_window_app(win);
    const appName = app?.get_name() ?? win.get_wm_class() ?? '';
    const title = win.get_title() ?? '';
    if (appName && title && title !== appName)
        return `${appName} — ${title}`;
    return appName || title;
}

// The window rectangle, clipped to the screen.
function windowRect(win) {
    const {x, y, width, height} = win.get_frame_rect();
    const left = Math.max(x, 0);
    const top = Math.max(y, 0);
    return {
        x: left,
        y: top,
        width: Math.min(x + width, global.stage.width) - left,
        height: Math.min(y + height, global.stage.height) - top,
    };
}

export function capturePath() {
    const dir = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'gnome-ai-lens']);
    GLib.mkdir_with_parents(dir, 0o700);
    const stamp = GLib.DateTime.new_now_local().format('%Y%m%d-%H%M%S');
    return GLib.build_filenamev([dir, `captura-${stamp}-${GLib.random_int_range(0, 1e6)}.png`]);
}

async function saveArea({x, y, width, height}) {
    const path = capturePath();
    const stream = Gio.File.new_for_path(path).replace(null, false,
        Gio.FileCreateFlags.PRIVATE, null);
    try {
        await new Shell.Screenshot().screenshot_area(x, y, width, height, stream);
    } finally {
        stream.close(null);
    }
    return path;
}

/**
 * Let the user select an area (or click a window) and save it as a PNG.
 *
 * @returns {Promise<{path: string, source: string} | null>} null if cancelled with Esc
 */
export async function captureArea() {
    if (Main.overview.visible) {
        Main.overview.hide();
        await delay(OVERVIEW_CLOSE_MS);
    }
    const rect = await new SelectArea().selectAsync();
    if (!rect)
        return null;
    let area = {x: rect.x, y: rect.y, width: rect.width, height: rect.height};
    const win = windowAt(area.x + area.width / 2, area.y + area.height / 2);
    if (area.width < CLICK_SIZE && area.height < CLICK_SIZE) {
        if (!win)
            return null;
        area = windowRect(win);
    }
    // Let the selection rectangle finish fading out before capturing.
    await delay(RUBBERBAND_FADE_MS);
    return {path: await saveArea(area), source: describeWindow(win)};
}
