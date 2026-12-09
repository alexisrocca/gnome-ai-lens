// Panel icon with the GNOME AI Lens menu.
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

export const LensIndicator = GObject.registerClass(
class LensIndicator extends PanelMenu.Button {
    /**
     * @param {string} iconPath
     * @param {{capture: Function, chat: Function, newConversation: Function}} actions
     */
    constructor(iconPath, actions) {
        super(0.5, 'GNOME AI Lens');
        this.add_child(new St.Icon({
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
            this.menu.addMenuItem(item);
        }
    }
});
