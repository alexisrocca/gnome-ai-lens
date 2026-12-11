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
// for). It is not a window to move nor to resize: whatever moves it, resizes it,
// maximizes or tiles it (a drag, a keyboard shortcut…), it goes back. A press outside
// it closes it, as one on its shade does in the app: on the desktop or the top bar
// (GNOME Shell sees it), or on another window (which then takes the focus: presses on
// windows go straight to them).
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
// The way in arrives fast and settles slowly (exponential ease out, close to Material's
// emphasized decelerate); the app's content arrives behind it, in layers. The way out
// accelerates, once the app has taken the content away.
const ENTER_TIME = 440;        // ms of the slide in
const FADE_IN_TIME = 90;       // ms of the fade at its start
const LEAVE_TIME = 220;        // ms of the slide out (shorter than the way in)
const CONFIGURES = GObject.signal_lookup('configure', Meta.Window) !== 0;  // GNOME 51+

function isImmersive(win) {
    // The Wayland app id (wm-class) arrives first; GTK's own one, later.
    const ownApp = win.get_wm_class() === APP_ID || win.get_gtk_application_id() === APP_ID;
    return ownApp && win.get_title() === IMMERSIVE_TITLE;
}

/**
 * Where it goes: against the right edge of a screen's work area, at its full height.
 *
 * @param {number} [monitor] - The screen (by default, the one the user is looking at).
 * @returns {number[]} x, y, width and height.
 */
function dockedRect(monitor = global.display.get_current_monitor()) {
    const area = Main.layoutManager.getWorkAreaForMonitor(monitor);
    const [, view] = SIZES.find(([screen]) => area.width >= screen);
    const width = Math.min(view, area.width);
    return [area.x + area.width - width, area.y, width, area.height];
}

function dock(win, rect = dockedRect(win.get_monitor())) {
    if (maximized(win))
        unmaximize(win);
    win.move_resize_frame(true, ...rect);
}

// The maximize API changed in GNOME 51.
function maximized(win) {
    return win.get_maximize_flags ? win.get_maximize_flags() !== 0 : win.get_maximized() !== 0;
}

function unmaximize(win) {
    if (win.set_unmaximize_flags)
        win.set_unmaximize_flags(Meta.MaximizeFlags.BOTH);
    else
        win.unmaximize(Meta.MaximizeFlags.BOTH);
}

function sameRect(rect, [x, y, width, height]) {
    return rect.x === x && rect.y === y && rect.width === width && rect.height === height;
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
        mode: Clutter.AnimationMode.EASE_OUT_EXPO,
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
 * @param {Set<Meta.Window>} grabbed - Windows being moved or resized by the user.
 * @returns {number[]}
 */
function follow(win, grabbed) {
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
    // Back in place whenever anything else puts it elsewhere (a drag goes back when it
    // ends), and never maximized nor tiled. If the screen does not let it be exactly
    // there, it stays as close as it got instead of trying again.
    let stuck = null;  // {target, result} when it was put back and did not get there
    const keepDocked = () => {
        if (!isImmersive(win) || grabbed.has(win) || !win.get_compositor_private())
            return;
        const target = dockedRect(win.get_monitor());
        const rect = win.get_frame_rect();
        if (!maximized(win)) {
            if (sameRect(rect, target))
                return;
            if (stuck && stuck.target.every((v, i) => v === target[i]) && sameRect(rect, stuck.result))
                return;
        }
        dock(win, target);
        const result = win.get_frame_rect();
        stuck = sameRect(result, target) ? null
            : {target, result: [result.x, result.y, result.width, result.height]};
    };
    for (const signal of ['position-changed', 'size-changed', 'notify::maximized-horizontally',
        'notify::maximized-vertically'])
        handlers.push(win.connect(signal, keepDocked));
    return handlers;
}

/**
 * Whether a press at (x, y) is on a window of the view's own: one shown for it, such
 * as the file chooser of the portal (transient for it).
 *
 * @param {Meta.Window} view - The immersive view.
 * @param {number} x - Stage coordinates of the press.
 * @param {number} y - Stage coordinates of the press.
 * @returns {boolean}
 */
function onItsWindows(view, x, y) {
    const under = global.get_window_actors().reverse().map(actor => actor.meta_window)
        .find(win => win.showing_on_its_workspace() && contains(win.get_frame_rect(), x, y));
    return Boolean(under) && under.find_root_ancestor() === view;
}

function contains(rect, x, y) {
    return x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height;
}

/**
 * Close the view on a press outside it. The press still goes where it was made. Not
 * while GNOME Shell shows something modal (the overview, a capture), which takes the
 * press for itself. A press on another window reaches the window without passing
 * through GNOME Shell, but gives it the focus: the view closes when the focus goes to
 * a window that is not its own (a dialog shown for it, such as the portal's file
 * chooser, is).
 *
 * @param {Map<Meta.Window, number[]>} followed - The app's windows.
 * @returns {Function} Stops doing it.
 */
function closeOnPressOutside(followed) {
    const views = () => [...followed.keys()].filter(win => isImmersive(win) &&
        win.showing_on_its_workspace());
    const focused = global.display.connect('notify::focus-window', () => {
        const focus = global.display.focus_window;
        if (!focus)
            return;  // GNOME Shell's own (the overview, a capture…)
        for (const view of views()) {
            if (focus.find_root_ancestor() !== view)
                view.delete(global.get_current_time());
        }
    });
    const pressed = global.stage.connect('captured-event', (_stage, event) => {
        const type = event.type();
        if ((type !== Clutter.EventType.BUTTON_PRESS && type !== Clutter.EventType.TOUCH_BEGIN) ||
            Main.modalCount > 0)
            return Clutter.EVENT_PROPAGATE;
        const [x, y] = event.get_coords();
        for (const view of views()) {
            if (!contains(view.get_frame_rect(), x, y) && !onItsWindows(view, x, y))
                view.delete(event.get_time());
        }
        return Clutter.EVENT_PROPAGATE;
    });
    return () => {
        global.display.disconnect(focused);
        global.stage.disconnect(pressed);
    };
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
        const handlers = follow(win, grabbed);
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
    const outside = closeOnPressOutside(followed);
    const grabbed = new Set();
    const grabbing = display.connect('grab-op-begin', (_display, win) => {
        if (win)
            grabbed.add(win);
    });
    const moved = display.connect('grab-op-end', (_display, win) => {
        grabbed.delete(win);
        if (win && isImmersive(win))
            dock(win);
    });
    return {
        // Stopping its transitions ends GNOME Shell's effect, which lets the actor go.
        settle: () => [...leaving].forEach(actor => actor.remove_all_transitions()),
        stop: () => {
            display.disconnect(created);
            display.disconnect(grabbing);
            display.disconnect(moved);
            global.window_manager.disconnect(mapped);
            global.window_manager.disconnect(destroyed);
            outside();
            [...followed.keys()].forEach(forget);
        },
    };
}
