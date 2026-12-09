// GNOME AI Lens: select an area of the screen and ask Claude about it.
//
// The extension only does what has to happen inside GNOME Shell: global shortcuts,
// the panel icon and the area capture. The chat is the gnome-ai-lens app, which
// receives the capture through `gnome-ai-lens --image`.
//
//   capture.js    area selector and capture
//   launcher.js   launches the app with an activation token
//   indicator.js  panel icon and menu
//
// The app can also request a capture over D-Bus (its capture button):
// local.arocca.GnomeAILensShell.Capture().
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {captureArea} from './capture.js';
import {LensIndicator} from './indicator.js';
import {launch} from './launcher.js';

const BUS_NAME = 'local.arocca.GnomeAILensShell';
const OBJECT_PATH = '/local/arocca/GnomeAILensShell';
const DBUS_IFACE = `
<node>
  <interface name="local.arocca.GnomeAILensShell">
    <method name="Capture"/>
  </interface>
</node>`;
const SHORTCUTS = ['capture-shortcut', 'chat-shortcut'];

export default class GnomeAILensExtension extends Extension {
    enable() {
        this._busy = false;
        this._settings = this.getSettings();

        this._indicator = new LensIndicator(`${this.path}/icons/gnome-ai-lens-symbolic.svg`, {
            capture: () => this.capture(),
            chat: () => launch(['--show']),
            newConversation: () => launch(['--new']),
        });
        Main.panel.addToStatusArea(this.uuid, this._indicator);

        const modes = Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW;
        const flags = Meta.KeyBindingFlags.IGNORE_AUTOREPEAT;
        Main.wm.addKeybinding('capture-shortcut', this._settings, flags, modes, () => this.capture());
        Main.wm.addKeybinding('chat-shortcut', this._settings, flags, modes, () => launch(['--toggle']));

        this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_IFACE, {
            Capture: () => {
                this.capture();
            },
        });
        this._dbus.export(Gio.DBus.session, OBJECT_PATH);
        this._busName = Gio.bus_own_name(Gio.BusType.SESSION, BUS_NAME,
            Gio.BusNameOwnerFlags.NONE, null, null, null);
    }

    disable() {
        for (const key of SHORTCUTS)
            Main.wm.removeKeybinding(key);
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
