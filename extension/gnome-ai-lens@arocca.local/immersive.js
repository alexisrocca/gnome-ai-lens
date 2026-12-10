// The app's immersive view (the whole chat over a shade, opened by the chat shortcut)
// goes against the right edge of the screen the user is looking at, at its full
// height: a Wayland app cannot place nor size its own windows like that. It is
// recognized by its app id and the title the app gives it.
//
// On GNOME 51 the window is configured in place before its first frame (the
// MetaWindow::configure signal); older versions move it once it is shown. The window
// manager's opening effect, which grows windows from the bottom, is replaced by a
// slide in from beyond the edge, drawn by the compositor; the app pops its bubbles in
// over it. Its closing effect is turned into the same slide, back out (as ddterm
// does: the effect is GNOME Shell's own, retargeted, so it ends as it would). The blur
// behind the chat is the app's own (CSS backdrop-filter, which GTK asks the compositor
// for). It is not a window to move: if it is moved anyway, it goes back.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const APP_ID = 'local.arocca.GnomeAILens';
const IMMERSIVE_TITLE = 'GNOME AI Lens · Vista inmersiva';
// Its width, from the (logical) width of the screen: [screen at least, window]. The
// app sets the chat's width from the window's (ui/immersive.py: 560, 480 or 400) and
// the shade takes the rest. Small or scaled screens get a narrower one, so that it
// does not cover most of them.
const SIZES = [[1600, 1000], [1200, 800], [0, 620]];
const ENTER_TIME = 380;        // ms of the slide in
const FADE_IN_TIME = 120;      // ms of the fade at its start
const LEAVE_TIME = 180;        // ms of the slide out (shorter than the way in)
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
    const [, view] = SIZES.find(([screen]) => area.width >= screen);
    const width = Math.min(view, area.width);
    return [area.x + area.width - width, area.y, width, area.height];
}

function dock(win) {
    const [x, y, width, height] = dockedRect();
    win.move_resize_frame(true, x, y, width, height);
}

/**
 * Whether to slide it: with reduced motion it only fades.
 *
 * @returns {boolean}
 */
function useMotion() {
    const settings = St.Settings.get();
    return !St.ReducedMotion || settings.reducedMotion !== St.ReducedMotion.REDUCE;
}

/**
 * While it slides, clip what would go past the right edge of its screen (onto a
 * screen to the right of it).
 *
 * @param {Meta.WindowActor} actor - The view's window actor.
 * @returns {Function} Stops clipping.
 */
function clipToScreen(actor) {
    const screen = global.display.get_monitor_geometry(actor.meta_window.get_monitor());
    const clip = () => {
        const visible = screen.x + screen.width - actor.x - actor.translation_x;
        actor.set_clip(0, 0, Math.max(0, visible), actor.height);
    };
    const id = actor.connect('notify::translation-x', clip);
    clip();
    return () => {
        actor.disconnect(id);
        actor.remove_clip();
    };
}

/**
 * The way in: from beyond the right edge to its place, fading in at the start.
 *
 * @param {Meta.WindowActor} actor - The view's window actor.
 */
function slideIn(actor) {
    if (!St.Settings.get().enable_animations)
        return;
    actor.opacity = 0;
    actor.ease({
        opacity: 255,
        duration: FADE_IN_TIME,
        mode: Clutter.AnimationMode.EASE_OUT_QUAD,
    });
    if (!useMotion())
        return;
    const unclip = clipToScreen(actor);
    actor.translation_x = actor.width;
    actor.ease({
        translation_x: 0,
        duration: ENTER_TIME,
        mode: Clutter.AnimationMode.EASE_OUT_QUINT,
        onStopped: unclip,
    });
}

/**
 * The way out: GNOME Shell has just started its closing effect (it fades the window
 * out while shrinking it) and ends it when its fade ends. The shrinking becomes a
 * slide out past the right edge, and the fade comes at its end.
 *
 * @param {Meta.WindowActor} actor - The view's window actor.
 */
function slideOut(actor) {
    const fade = actor.get_transition('opacity');
    if (!fade)
        return;  // GNOME Shell does not animate it (animations off, another workspace…)
    for (const name of ['scale-x', 'scale-y']) {
        const scale = actor.get_transition(name);
        if (scale) {
            scale.set_from(1.0);
            scale.set_to(1.0);
            scale.duration = LEAVE_TIME;
        }
    }
    fade.duration = LEAVE_TIME;
    fade.progress_mode = Clutter.AnimationMode.EASE_IN_CUBIC;
    if (!useMotion())
        return;
    const unclip = clipToScreen(actor);
    actor.ease({
        translation_x: actor.width,
        duration: LEAVE_TIME,
        mode: Clutter.AnimationMode.EASE_IN_QUAD,
        onStopped: unclip,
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
    return handlers;
}

/**
 * Dock the immersive view each time it appears, and draw its way in and out.
 *
 * @returns {{settle: Function, stop: Function}} settle() ends a way out under way at
 *   once (before capturing the screen); stop() stops doing all of it.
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
    // After GNOME Shell's own handler, which has started the closing effect.
    const leaving = new Set();  // actors on their way out
    const destroyed = global.window_manager.connect('destroy', (_wm, actor) => {
        if (!isImmersive(actor.meta_window))
            return;
        slideOut(actor);
        leaving.add(actor);
        actor.connect('destroy', () => leaving.delete(actor));
    });
    const moved = display.connect('grab-op-end', (_display, win) => {
        if (win && isImmersive(win))
            dock(win);
    });
    return {
        // Stopping its transitions ends GNOME Shell's effect, which lets the actor go.
        settle: () => [...leaving].forEach(actor => actor.remove_all_transitions()),
        stop: () => {
            display.disconnect(created);
            display.disconnect(moved);
            global.window_manager.disconnect(mapped);
            global.window_manager.disconnect(destroyed);
            [...followed.keys()].forEach(forget);
        },
    };
}
