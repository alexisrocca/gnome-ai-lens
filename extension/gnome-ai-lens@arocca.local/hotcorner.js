// A corner of the screen opens the immersive view, as the top-left one opens the
// overview: the bottom-right one, or the one chosen ('hot-corner-position'; the
// top-left one is GNOME Shell's). It works as GNOME Shell's own hot corner
// (ui/layout.js): two pointer barriers along the edges at the corner, and a trigger
// when the pointer pushes against them hard enough (a PressureBarrier), not when it
// merely passes by. Only the corners of the whole desktop: none where another screen
// continues beside or beyond it. It is off on a screen with a full-screen window, and
// while a button is held (dragging something to the corner is not asking for the chat).
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const PRESSURE_THRESHOLD = 100;  // px pushed against the edges (as GNOME Shell's)
const PRESSURE_TIMEOUT = 1000;   // ms within which they count
const SIZE = 32;                 // px of each edge that pushes (the top panel's height)
const POSITIONS = ['bottom-right', 'top-right', 'bottom-left'];
const HELD = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK |
    Clutter.ModifierType.BUTTON3_MASK;

function inside(monitor, x, y) {
    return x >= monitor.x && x < monitor.x + monitor.width &&
        y >= monitor.y && y < monitor.y + monitor.height;
}

/**
 * Where a screen's corner is.
 *
 * @param {object} monitor - Main.layoutManager's monitor.
 * @param {string} position - One of POSITIONS.
 * @returns {object} The corner (x, y), the point just beyond it on each edge (beside,
 *   beyond) and, for each edge, the direction the pointer may go (away from it).
 */
function place(monitor, position) {
    const right = position.endsWith('right');
    const bottom = position.startsWith('bottom');
    const x = right ? monitor.x + monitor.width : monitor.x;
    const y = bottom ? monitor.y + monitor.height : monitor.y;
    const inX = right ? x - 1 : x;  // the corner's pixel
    const inY = bottom ? y - 1 : y;
    return {
        x, y, right, bottom,
        beside: [right ? x : x - 1, inY],
        beyond: [inX, bottom ? y : y - 1],
        alongX: right ? Meta.BarrierDirection.NEGATIVE_X : Meta.BarrierDirection.POSITIVE_X,
        alongY: bottom ? Meta.BarrierDirection.NEGATIVE_Y : Meta.BarrierDirection.POSITIVE_Y,
    };
}

/**
 * The corner of one screen.
 *
 * @param {object} monitor - Main.layoutManager's monitor.
 * @param {string} position - One of POSITIONS.
 * @param {Function} onTrigger - What it does.
 * @returns {Function} Removes it.
 */
function corner(monitor, position, onTrigger) {
    const {x, y, right, bottom, alongX, alongY} = place(monitor, position);
    const pressure = new Layout.PressureBarrier(PRESSURE_THRESHOLD, PRESSURE_TIMEOUT,
        Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW);
    pressure.setEventFilter(() => (global.get_pointer()[2] & HELD) !== 0);
    pressure.connect('trigger', () => {
        if (!monitor.inFullscreen)
            onTrigger();
    });
    const [y1, y2] = bottom ? [y - SIZE, y] : [y, y + SIZE];
    const [x1, x2] = right ? [x - SIZE, x] : [x, x + SIZE];
    const barriers = [
        // Its directions are the ones the pointer may go: back, away from the edge.
        new Meta.Barrier({backend: global.backend, x1: x, x2: x, y1, y2, directions: alongX}),
        new Meta.Barrier({backend: global.backend, x1, x2, y1: y, y2: y, directions: alongY}),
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
 * @param {Gio.Settings} settings - The extension's ('hot-corner', 'hot-corner-position').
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
        let position = settings.get_string('hot-corner-position');
        if (!POSITIONS.includes(position))
            position = POSITIONS[0];
        const monitors = Main.layoutManager.monitors;
        for (const monitor of monitors) {
            const {beside, beyond} = place(monitor, position);
            const continued = monitors.some(other => other !== monitor &&
                (inside(other, ...beside) || inside(other, ...beyond)));
            if (!continued)
                removers.push(corner(monitor, position, onTrigger));
        }
    };
    const changed = settings.connect('changed::hot-corner', update);
    const moved = settings.connect('changed::hot-corner-position', update);
    const monitorsChanged = Main.layoutManager.connect('monitors-changed', update);
    update();
    return {
        destroy() {
            settings.disconnect(changed);
            settings.disconnect(moved);
            Main.layoutManager.disconnect(monitorsChanged);
            removers.forEach(remove => remove());
            removers = [];
        },
    };
}
