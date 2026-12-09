// Open windows for the app's "add a window" menu: list them, capture one of them
// (even when other windows cover it) or capture the whole screen.
//
// These captures need no interaction, so they are only allowed while the
// GNOME AI Lens chat has focus: no other program can use them to take silent
// screenshots (GNOME Shell's own Screenshot D-Bus API restricts its callers too).
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

// capture.js imports screenshot.js, which promisifies Shell.Screenshot.
import {capturePath, describeWindow} from './capture.js';

const APP_ID = 'local.arocca.GnomeAILens';
// Time for the stage to repaint what was behind the hidden chat before capturing:
// until then, the area it covered still holds its last (culled) contents.
const REPAINT_MS = 150;
const LISTED_TYPES = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG];

function appOf(win) {
    return Shell.WindowTracker.get_default().get_window_app(win);
}

function isOwnWindow(win) {
    return win.get_gtk_application_id() === APP_ID || win.get_wm_class() === APP_ID ||
        appOf(win)?.get_id() === `${APP_ID}.desktop`;
}

/** Throws unless the GNOME AI Lens chat is the focused window. */
export function checkCaller() {
    const focused = global.display.get_focus_window();
    if (!focused || !isOwnWindow(focused))
        throw new Error('solo disponible desde la ventana de GNOME AI Lens');
}

// Windows a user would switch to, most recently used first, without the chat itself.
function openWindows() {
    return global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null)
        .filter(win => LISTED_TYPES.includes(win.get_window_type()) &&
            !win.is_skip_taskbar() && !isOwnWindow(win));
}

/**
 * @returns {Array<[number, string, string, string]>} [id, app name, window title,
 *   desktop file id of the app ('' if unknown)] for each window
 */
export function listWindows() {
    return openWindows().map(win => {
        const app = appOf(win);
        return [win.get_id(), app?.get_name() ?? win.get_wm_class() ?? '',
            win.get_title() ?? '', app?.get_id() ?? ''];
    });
}

async function saveTexture(texture, geometry, scale) {
    const path = capturePath();
    const stream = Gio.File.new_for_path(path).replace(null, false,
        Gio.FileCreateFlags.PRIVATE, null);
    try {
        await Shell.Screenshot.composite_to_stream(texture, ...geometry, scale,
            null, 0, 0, 1, stream);
    } finally {
        stream.close(null);
    }
    return path;
}

/**
 * Capture a window by id, cropped to its frame (without client-side shadows).
 *
 * @returns {Promise<{path: string, source: string}>}
 */
export async function captureWindow(id) {
    const win = openWindows().find(w => w.get_id() === id);
    if (!win)
        throw new Error('la ventana ya no está abierta');
    const actor = win.get_compositor_private();
    const texture = actor?.paint_to_content(null)?.get_texture();
    if (!texture)
        throw new Error('la ventana no se está mostrando (¿está minimizada?)');
    const scale = actor.get_resource_scale();
    const frame = win.get_frame_rect();
    const buffer = win.get_buffer_rect();
    const geometry = [(frame.x - buffer.x) * scale, (frame.y - buffer.y) * scale,
        frame.width * scale, frame.height * scale];
    return {path: await saveTexture(texture, geometry, scale), source: describeWindow(win)};
}

/**
 * Capture every monitor as the user sees it, without the GNOME AI Lens windows.
 *
 * @returns {Promise<string>} the PNG path
 */
export async function captureScreen() {
    const hidden = global.get_window_actors()
        .filter(actor => actor.visible && actor.meta_window && isOwnWindow(actor.meta_window));
    hidden.forEach(actor => actor.hide());
    const path = capturePath();
    await new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, REPAINT_MS, () => {
        resolve();
        return GLib.SOURCE_REMOVE;
    }));
    const stream = Gio.File.new_for_path(path).replace(null, false,
        Gio.FileCreateFlags.PRIVATE, null);
    try {
        await new Shell.Screenshot().screenshot(false, stream);
    } finally {
        stream.close(null);
        hidden.forEach(actor => actor.show());
    }
    return path;
}
