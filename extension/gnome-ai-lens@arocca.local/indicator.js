// Panel icon with the GNOME AI Lens menu.
//
// A plain PanelMenu.Button rather than a GObject subclass: GObject type names are
// global to GNOME Shell, so a registered class could not be registered again when
// a new version of the extension is loaded without logging out.
import Gio from 'gi://Gio';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

/**
 * @param {string} iconPath
 * @param {{capture: Function, chat: Function, newConversation: Function}} actions
 * @returns {PanelMenu.Button}
 */
export function createIndicator(iconPath, actions) {
    const indicator = new PanelMenu.Button(0.5, 'GNOME AI Lens');
    indicator.add_child(new St.Icon({
        gicon: Gio.icon_new_for_string(iconPath),
        style_class: 'system-status-icon',
    }));
    for (const [label, action] of [
        ['Marcar zona de pantalla', actions.capture],
        ['Abrir chat', actions.chat],
        ['Nueva conversación', actions.newConversation],
    ]) {
        const item = new PopupMenu.PopupMenuItem(label);
        item.connect('activate', () => action());
        indicator.menu.addMenuItem(item);
    }
    return indicator;
}
