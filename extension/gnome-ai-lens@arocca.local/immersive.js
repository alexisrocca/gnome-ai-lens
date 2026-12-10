// The app's immersive view (the whole chat over a shade, opened by the chat shortcut)
// goes against the right edge of the screen the user is looking at, at its full
// height: a Wayland app cannot place nor size its own windows like that. It is
// recognized by its app id and the title the app gives it.
//
// On GNOME 51 the window is configured in place before its first frame (the
// MetaWindow::configure signal); older versions move it once it is shown. The window
// manager's opening effect, which grows windows from the bottom, is replaced by a
// fade with a slide from the edge, drawn by the compositor; the app pops its bubbles
// in over it. It is not a window to move: if it is moved anyway, it goes back.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const APP_ID = 'local.arocca.GnomeAILens';
const IMMERSIVE_TITLE = 'GNOME AI Lens · Vista inmersiva';
const VIEW_WIDTH = 760;   // as ui/immersive.py: the chat plus its shade
const ENTER_TIME = 420;   // ms
const ENTER_SHIFT = 96;   // px it slides in from
const CONFIGURES = GObject.signal_lookup('configure', Meta.Window) !== 0;  // GNOME 51+

function isImmersive(win) {
    // The Wayland app id (wm-class) arrives first; GTK's own one, later.
    const ownApp = win.get_wm_class() === APP_ID || win.get_gtk_application_id() === APP_ID;
    return ownApp && win.get_title() === IMMERSIVE_TITLE;
}

/**
 * Where it goes: against the right edge of the current screen's work area, at its
 * full height.
 *
 * @returns {number[]} x, y, width and height.
 */
function dockedRect() {
    const area = Main.layoutManager.getWorkAreaForMonitor(global.display.get_current_monitor());
    const width = Math.min(VIEW_WIDTH, area.width);
    return [area.x + area.width - width, area.y, width, area.height];
}

function dock(win) {
    const [x, y, width, height] = dockedRect();
    win.move_resize_frame(true, x, y, width, height);
}

function slideIn(actor) {
    actor.opacity = 0;
    actor.translation_x = ENTER_SHIFT;
    actor.ease({
        opacity: 255,
        translation_x: 0,
        duration: ENTER_TIME,
        mode: Clutter.AnimationMode.EASE_OUT_QUINT,
    });
}

/**
 * Follow the app's windows; returns the signal ids to disconnect when it goes.
 *
 * @param {Meta.Window} win - A new window.
 * @returns {number[]}
 */
function follow(win) {
    const skipEffect = () => {
        const actor = win.get_compositor_private();
        if (actor)
            Main.wm.skipNextEffect(actor);
    };
    const handlers = [];
    if (CONFIGURES) {
        handlers.push(win.connect('configure', (_win, config) => {
            if (!isImmersive(win))
                return;
            const [x, y, width, height] = dockedRect();
            config.set_position(x, y);
            config.set_size(width, height);
            if (config.get_is_initial())
                skipEffect();
        }));
    } else {
        // Its title and app id arrive before its first frame.
        for (const signal of ['notify::title', 'notify::wm-class']) {
            handlers.push(win.connect(signal, () => {
                if (isImmersive(win))
                    skipEffect();
            }));
        }
    }
    handlers.push(win.connect('shown', () => {
        if (!isImmersive(win))
            return;
        if (!CONFIGURES)
            dock(win);
        win.make_above();
    }));
    // It goes away faded out already (the app does it): no closing effect either.
    handlers.push(win.connect('unmanaging', () => {
        if (isImmersive(win))
            skipEffect();
    }));
    return handlers;
}

/**
 * Dock the immersive view each time it appears, and draw its entrance. Returns a
 * function that stops doing it.
 *
 * @returns {Function}
 */
export function placeImmersive() {
    const display = global.display;
    const followed = new Map();  // window -> signal ids
    const forget = win => {
        followed.get(win)?.forEach(id => win.disconnect(id));
        followed.delete(win);
    };
    const created = display.connect('window-created', (_display, win) => {
        const handlers = follow(win);
        handlers.push(win.connect('unmanaged', () => forget(win)));
        followed.set(win, handlers);
    });
    const mapped = global.window_manager.connect('map', (_wm, actor) => {
        if (isImmersive(actor.meta_window))
            slideIn(actor);
    });
    const moved = display.connect('grab-op-end', (_display, win) => {
        if (win && isImmersive(win))
            dock(win);
    });
    return () => {
        display.disconnect(created);
        display.disconnect(moved);
        global.window_manager.disconnect(mapped);
        [...followed.keys()].forEach(forget);
    };
}
