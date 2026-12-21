import {QuickToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import {MonitorConstraint} from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const RUNTIME_DIRECTORY = '/run/facial-unlock';
const SCAN_DISPLAY_SECONDS = 12;

export default class FacialUnlockAnimations extends Extension {
    enable() {
        const overlay = new St.Widget({layout_manager: new Clutter.BinLayout(), reactive: false});
        overlay.add_constraint(new MonitorConstraint({primary: true}));
        Main.layoutManager.addTopChrome(overlay);
        this._overlay = overlay;

        this._indicator = new St.BoxLayout({
            style_class: 'facial-unlock-indicator',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.START,
            visible: false,
        });
        this._ring = new St.Widget({
            style_class: 'facial-unlock-ring',
            x_align: Clutter.ActorAlign.CENTER,
            pivot_point: new Graphene.Point({x: 0.5, y: 0.5}),
        });
        this._indicator.add_child(this._ring);
        this._indicator.add_child(new St.Label({text: 'Reconhecendo rosto…', x_align: Clutter.ActorAlign.CENTER}));
        overlay.add_child(this._indicator);

        this._directory = Gio.File.new_for_path(RUNTIME_DIRECTORY);
        try {
            this._watcher = this._directory.monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._watcher.connectObject('changed', (_monitor, file) => {
                if (this._isScanFile(file.get_basename()))
                    this._refresh();
            }, this._indicator);
        } catch (error) {
            console.warn(`Facial Unlock: ${error.message}`);
        }
        Main.sessionMode.connectObject('updated', () => this._refresh(), overlay);
        Main.layoutManager.modalDialogGroup.connectObject('child-added', (_group, dialog) => {
            if (dialog.constructor.name === 'AuthenticationDialog')
                dialog.connectObject('opened', () => this._animatePrompt(dialog), overlay);
        }, overlay);
        this._settings = new SystemIndicator();
        this._shortcut = new QuickToggle({
            title: 'Desbloqueio facial',
            gicon: Gio.icon_new_for_string('/usr/share/icons/hicolor/scalable/apps/facial-unlock.svg'),
            toggleMode: false,
            visible: false,
        });
        this._shortcut.connect('clicked', () => {
            if (Main.sessionMode.isLocked || !Main.sessionMode.allowSettings)
                return;
            Main.panel.statusArea.quickSettings.menu.close();
            Gio.Subprocess.new(['/usr/bin/facial-unlock'], Gio.SubprocessFlags.NONE);
        });
        this._settings.quickSettingsItems.push(this._shortcut);
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._settings);
        this._refresh();
    }

    _isScanFile(name) {
        const user = GLib.get_user_name();
        return name.startsWith(`lock-${user}-`) || name.startsWith(`system-${user}-`);
    }

    _refresh() {
        const locked = Main.sessionMode.isLocked;
        this._shortcut.visible = !locked && Main.sessionMode.allowSettings;
        const prefix = `${locked ? 'lock' : 'system'}-${GLib.get_user_name()}-`;
        const now = GLib.get_real_time() / GLib.USEC_PER_SEC;
        let active = false;

        try {
            const files = this._directory.enumerate_children('standard::name,time::modified',
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, null);
            try {
                for (let info; (info = files.next_file(null));) {
                    if (!info.get_name().startsWith(prefix))
                        continue;
                    const age = now - Number(info.get_attribute_uint64('time::modified'));
                    if (age >= 0 && age <= SCAN_DISPLAY_SECONDS) {
                        active = true;
                        break;
                    }
                }
            } finally {
                files.close(null);
            }
        } catch (error) {
            if (!error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND))
                console.warn(`Facial Unlock: ${error.message}`);
        }
        if (this._expiryId) {
            GLib.source_remove(this._expiryId);
            this._expiryId = 0;
        }
        if (active) {
            this._expiryId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
                this._expiryId = 0;
                this._refresh();
                return GLib.SOURCE_REMOVE;
            });
        }
        if (this._indicator.visible === active)
            return;
        this._indicator.visible = active;
        this._ring.remove_all_transitions();
        this._ring.set({opacity: 255, scale_x: 1, scale_y: 1});
        if (active && this._motionEnabled())
            this._pulse(false);
    }

    _motionEnabled() {
        return St.Settings.get().enable_animations &&
            St.Settings.get().reducedMotion !== St.ReducedMotion.REDUCE;
    }

    _pulse(expanded) {
        if (!this._indicator.visible || !this._motionEnabled())
            return;
        this._ring.ease({
            scale_x: expanded ? 1 : 1.2,
            scale_y: expanded ? 1 : 1.2,
            opacity: expanded ? 255 : 130,
            duration: 420,
            mode: Clutter.AnimationMode.EASE_IN_OUT_SINE,
            onComplete: () => this._pulse(!expanded),
        });
    }

    _animatePrompt(dialog) {
        if (Main.sessionMode.isLocked || !this._motionEnabled() || !dialog.dialogLayout)
            return;
        dialog.dialogLayout.translation_y = 8;
        dialog.dialogLayout.ease({
            translation_y: 0,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    disable() {
        this._shortcut?.destroy();
        this._shortcut = null;
        this._settings?.destroy();
        this._settings = null;
        if (this._expiryId)
            GLib.source_remove(this._expiryId);
        this._expiryId = 0;
        this._watcher?.cancel();
        this._watcher = null;
        this._overlay?.destroy();
        this._overlay = null;
        this._indicator = null;
        this._ring = null;
        this._directory = null;
    }
}
