// The bottom-right corner of the screen opens the immersive view, as the top-left one
// opens the overview. It works as GNOME Shell's own hot corner (ui/layout.js): two
// pointer barriers along the edges at the corner, and a trigger when the pointer
// pushes against them hard enough (a PressureBarrier), not when it merely passes by.
// Only the corners of the whole desktop: none where another screen continues to the
// right or below. It is off on a screen with a full-screen window, and while a button is
// held (dragging something to the corner is not asking for the chat).
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const PRESSURE_THRESHOLD = 100;  // px pushed against the edges (as GNOME Shell's)
const PRESSURE_TIMEOUT = 1000;   // ms within which they count
const SIZE = 32;                 // px of each edge that pushes (the top panel's height)
const HELD = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK |
    Clutter.ModifierType.BUTTON3_MASK;

function inside(monitor, x, y) {
    return x >= monitor.x && x < monitor.x + monitor.width &&
        y >= monitor.y && y < monitor.y + monitor.height;
}

/**
 * The corner of one screen.
 *
 * @param {object} monitor - Main.layoutManager's monitor.
 * @param {Function} onTrigger - What it does.
 * @returns {Function} Removes it.
 */
function corner(monitor, onTrigger) {
    const right = monitor.x + monitor.width;
    const bottom = monitor.y + monitor.height;
    const pressure = new Layout.PressureBarrier(PRESSURE_THRESHOLD, PRESSURE_TIMEOUT,
        Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW);
    pressure.setEventFilter(() => (global.get_pointer()[2] & HELD) !== 0);
    pressure.connect('trigger', () => {
        if (!monitor.inFullscreen)
            onTrigger();
    });
    const barriers = [
        // Its directions are the ones the pointer may go: back, away from the edge.
        new Meta.Barrier({
            backend: global.backend,
            x1: right, x2: right, y1: bottom - SIZE, y2: bottom,
            directions: Meta.BarrierDirection.NEGATIVE_X,
        }),
        new Meta.Barrier({
            backend: global.backend,
            x1: right - SIZE, x2: right, y1: bottom, y2: bottom,
            directions: Meta.BarrierDirection.NEGATIVE_Y,
        }),
    ];
    for (const barrier of barriers)
        pressure.addBarrier(barrier);
    return () => {
        pressure.destroy();
        for (const barrier of barriers)
            barrier.destroy();
    };
}

/**
 * Keep the corners while the setting is on, following the screens.
 *
 * @param {Gio.Settings} settings - The extension's ('hot-corner').
 * @param {Function} onTrigger - What a corner does.
 * @returns {{destroy: Function}}
 */
export function watchCorners(settings, onTrigger) {
    let removers = [];
    const update = () => {
        removers.forEach(remove => remove());
        removers = [];
        if (!settings.get_boolean('hot-corner'))
            return;
        const monitors = Main.layoutManager.monitors;
        for (const monitor of monitors) {
            const right = monitor.x + monitor.width;
            const bottom = monitor.y + monitor.height;
            const continued = monitors.some(other => other !== monitor &&
                (inside(other, right, bottom - 1) || inside(other, right - 1, bottom)));
            if (!continued)
                removers.push(corner(monitor, onTrigger));
        }
    };
    const changed = settings.connect('changed::hot-corner', update);
    const monitorsChanged = Main.layoutManager.connect('monitors-changed', update);
    update();
    return {
        destroy() {
            settings.disconnect(changed);
            Main.layoutManager.disconnect(monitorsChanged);
            removers.forEach(remove => remove());
            removers = [];
        },
    };
}
