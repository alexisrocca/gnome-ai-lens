// GNOME AI Lens: select an area of the screen and ask Claude about it.
//
// The extension only does what has to happen inside GNOME Shell: global shortcuts,
// the panel icon and the area capture. The chat is the gnome-ai-lens app, which
// receives the capture through `gnome-ai-lens --image`.
//
//   capture.js    area selector and capture
//   windows.js    open windows: list, capture one, capture the whole screen
//   launcher.js   launches the app with an activation token
//   immersive.js  docks the app's immersive view to the right edge (the chat shortcut)
//   hotcorner.js  a corner of the screen (the bottom-right one) opens it too
//   indicator.js  panel icon and menu
//
// The app talks to it over D-Bus (local.arocca.GnomeAILensShell): Capture() for its
// capture button, and ListWindows(), CaptureWindow() and CaptureScreen() for its
// "add a window" menu.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {captureArea} from './capture.js';
import {createIndicator} from './indicator.js';
import {launch} from './launcher.js';
import {placeImmersive} from './immersive.js';
import {watchCorners} from './hotcorner.js';
import {captureScreen, captureWindow, checkCaller, listWindows} from './windows.js';

const BUS_NAME = 'local.arocca.GnomeAILensShell';
const OBJECT_PATH = '/local/arocca/GnomeAILensShell';
const DBUS_IFACE = `
<node>
  <interface name="local.arocca.GnomeAILensShell">
    <method name="Capture"/>
    <method name="ListWindows">
      <arg name="windows" type="a(tsss)" direction="out"/>
    </method>
    <method name="CaptureWindow">
      <arg name="id" type="t" direction="in"/>
      <arg name="path" type="s" direction="out"/>
      <arg name="source" type="s" direction="out"/>
    </method>
    <method name="CaptureScreen">
      <arg name="path" type="s" direction="out"/>
    </method>
  </interface>
</node>`;
const SHORTCUTS = ['capture-shortcut', 'chat-shortcut'];

// Answer a D-Bus call with what produce() returns, or with its error message.
// Only while the chat has focus: see windows.js.
async function reply(invocation, produce) {
    try {
        checkCaller();
        invocation.return_value(await produce());
    } catch (error) {
        invocation.return_error_literal(Gio.DBusError, Gio.DBusError.FAILED, error.message);
    }
}

export default class GnomeAILensExtension extends Extension {
    enable() {
        this._busy = false;
        this._settings = this.getSettings();

        this._indicator = createIndicator(`${this.path}/icons/gnome-ai-lens-symbolic.svg`, {
            capture: () => this.capture(),
            chat: () => launch(['--show']),
            newConversation: () => launch(['--new']),
        });
        Main.panel.addToStatusArea(this.uuid, this._indicator);

        const modes = Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW;
        const flags = Meta.KeyBindingFlags.IGNORE_AUTOREPEAT;
        Main.wm.addKeybinding('capture-shortcut', this._settings, flags, modes, () => this.capture());
        Main.wm.addKeybinding('chat-shortcut', this._settings, flags, modes, () => launch(['--immersive']));
        this._immersive = placeImmersive();
        this._corners = watchCorners(this._settings, () => launch(['--immersive']));

        this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_IFACE, {
            Capture: () => {
                this.capture();
            },
            ListWindowsAsync: (_params, invocation) => {
                reply(invocation, () => new GLib.Variant('(a(tsss))', [listWindows()]));
            },
            CaptureWindowAsync: ([id], invocation) => {
                reply(invocation, async () => {
                    const {path, source} = await captureWindow(id);
                    return new GLib.Variant('(ss)', [path, source]);
                });
            },
            CaptureScreenAsync: (_params, invocation) => {
                this._immersive.settle();
                reply(invocation, async () => new GLib.Variant('(s)', [await captureScreen()]));
            },
        });
        this._dbus.export(Gio.DBus.session, OBJECT_PATH);
        this._busName = Gio.bus_own_name(Gio.BusType.SESSION, BUS_NAME,
            Gio.BusNameOwnerFlags.NONE, null, null, null);
    }

    disable() {
        for (const key of SHORTCUTS)
            Main.wm.removeKeybinding(key);
        this._corners?.destroy();
        this._corners = null;
        this._immersive?.stop();
        this._immersive = null;
        if (this._busName) {
            Gio.bus_unown_name(this._busName);
            this._busName = 0;
        }
        this._dbus?.unexport();
        this._dbus = null;
        this._indicator?.destroy();
        this._indicator = null;
        this._settings = null;
    }

    // Select an area and send it to the app. One at a time.
    async capture() {
        if (this._busy)
            return;
        this._busy = true;
        this._immersive.settle();  // not in the shot
        try {
            const shot = await captureArea();
            if (shot) {
                const args = ['--image', shot.path];
                if (shot.source)
                    args.push('--source', shot.source);
                launch(args);
            }
        } catch (error) {
            console.error(`GNOME AI Lens: capture failed: ${error.message}`);
            Main.notifyError('GNOME AI Lens', `No se pudo capturar: ${error.message}`);
        } finally {
            this._busy = false;
        }
    }
}
