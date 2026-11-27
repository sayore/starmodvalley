"""GTK desktop composition; domain modules never depend on this module."""
from datetime import datetime
from pathlib import Path
import threading
import time

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, GLib, Gtk

from .backups import BackupRepository
from .installer import CurseForgeProvider, ModpackInstaller, install_smapi
from .runtime import game_running, launch, open_path, operation_lock, wait_for_smapi
from .installation import platform, smapi_executable
from .settings import OperationError, Settings


CSS = b"""
window { background: #14251e; color: #eef3df; }
.hero { background: #20392c; border-radius: 18px; padding: 26px; }
.title { font-size: 32px; font-weight: 800; color: #f0d58b; }
.subtitle { color: #b7cdb9; font-size: 14px; }
.card { background: #203329; border-radius: 12px; padding: 18px; }
.heading { font-weight: 700; font-size: 19px; }
button { border-radius: 9px; padding: 10px 16px; }
button.suggested-action { background: #edce83; color: #213127; font-weight: bold; }
entry { padding: 7px; }
list row { padding: 10px; }
.status { padding: 12px; color: #f0d58b; }
"""


def label(text, css=None):
    widget = Gtk.Label(label=text, xalign=0)
    widget.set_wrap(True)
    if css:
        widget.add_css_class(css)
    return widget


def box(vertical=True, css=None):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=12)
    if css:
        widget.add_css_class(css)
    return widget


class Window(Gtk.ApplicationWindow):
    def __init__(self, application, settings):
        super().__init__(application=application, title='StarModValley')
        self.settings = settings
        self.busy = False
        self.set_default_size(940, 760)
        self.connect('close-request', self.on_close)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        outer = box()
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(outer, 'set_margin_' + side)(24)
        self.set_child(outer)
        hero = box(css='hero')
        hero.append(label('StarModValley', 'title'))
        hero.append(label('Dein Tal. Deine Mods. Deine Spielstände.', 'subtitle'))
        self.summary = label('Installation wird geprüft …')
        hero.append(self.summary)
        self.play = self.button('▶  Spielen · mit Backup', self.start_game, primary=True)
        hero.append(self.play)
        outer.append(hero)

        self.tabs = Gtk.Notebook()
        self.tabs.set_vexpand(True)
        outer.append(self.tabs)
        self.build_backups()
        self.build_install()
        self.build_settings()
        footer = box(False)
        self.spinner = Gtk.Spinner()
        footer.append(self.spinner)
        self.status = label('Bereit.', 'status')
        self.status.set_hexpand(True)
        footer.append(self.status)
        outer.append(footer)
        self.refresh()
        GLib.timeout_add_seconds(3, self.refresh_status)

    def button(self, text, callback, primary=False):
        widget = Gtk.Button(label=text)
        widget.connect('clicked', lambda _button: callback())
        if primary:
            widget.add_css_class('suggested-action')
        return widget

    def page(self, title):
        page = box(css='card')
        self.tabs.append_page(page, Gtk.Label(label=title))
        return page

    def build_backups(self):
        page = self.page('Spielstände & Backups')
        page.append(label('Ein guter Tag beginnt mit einem Backup.', 'heading'))
        self.saves_label = label('')
        page.append(self.saves_label)
        row = box(False)
        row.append(self.button('Jetzt sichern', lambda: self.run('Backup erstellen …', self.create_backup)))
        row.append(self.button('Aktualisieren', self.refresh))
        row.append(self.button('Backup-Ordner', lambda: self.open_folder(self.settings.data / 'backups')))
        page.append(row)
        self.backup_list = Gtk.ListBox()
        self.backup_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_min_content_height(150)
        scroll.set_child(self.backup_list)
        page.append(scroll)
        row = box(False)
        row.append(self.button('Wiederherstellen …', self.restore))
        row.append(self.button('Löschen …', self.delete))
        page.append(row)
        page.append(label('Vor jeder Wiederherstellung wird der aktuelle Stand gesichert. SMAPI-Backups werden mit angezeigt und nicht gelöscht.', 'subtitle'))

    def build_install(self):
        page = self.page('Mods installieren')
        page.append(label('Ein Zuhause für dein Modpack', 'heading'))
        page.append(label('Wähle eine .cfmodpack-Datei. Die festgelegten Mod-Versionen und Pack-Einstellungen werden gemeinsam installiert.'))
        page.append(self.button('Modpack auswählen und installieren …', lambda: self.choose('Modpack auswählen', '*.cfmodpack', self.confirm_pack)))
        page.append(label('Dabei wird der gesamte Mods-Ordner ersetzt. Eigene zusätzliche Mods und Einstellungen bleiben im gesicherten alten Ordner erhalten.', 'subtitle'))
        page.append(self.button('Vorherige Mod-Installationen öffnen', lambda: self.open_folder(self.settings.game / '.starmodvalley-mod-backups')))
        page.append(Gtk.Separator())
        page.append(label('SMAPI', 'heading'))
        page.append(label('SMAPI lädt die Mods. Linux und Windows/Proton werden automatisch erkannt. Wähle zur Einrichtung das offizielle Installer-ZIP.'))
        page.append(self.button('SMAPI aus Installer-ZIP installieren …', lambda: self.choose('Offizielles SMAPI-installer.zip auswählen', '*.zip', self.confirm_smapi)))
        link = Gtk.LinkButton(uri='https://smapi.io/', label='SMAPI von der offiziellen Website herunterladen')
        page.append(link)
        page.append(label('Bei Proton muss Steam über den StarModValley-Startadapter starten. Auf diesem Rechner ist die Steam-Startoption eingerichtet; die Schritte für andere Rechner stehen in der README.', 'subtitle'))

    def build_settings(self):
        page = self.page('Ordner & Diagnose')
        self.entries = {}
        for key, title in [('game', 'Stardew-Valley-Spielordner'), ('saves', 'Spielstände'), ('data', 'Manager-Daten & Backups'), ('cache', 'Download-Cache')]:
            page.append(label(title))
            entry = Gtk.Entry()
            entry.set_text(str(getattr(self.settings, key)))
            page.append(entry)
            self.entries[key] = entry
        page.append(self.button('Ordner speichern', self.save_settings))
        row = box(False)
        row.append(self.button('Spielordner', lambda: self.open_folder(self.settings.game)))
        row.append(self.button('SMAPI-Log', lambda: self.open_folder(self.settings.saves.parent / 'ErrorLogs/SMAPI-latest.txt')))
        row.append(self.button('Starter-Log', lambda: self.open_folder(self.settings.data / 'launch.log')))
        page.append(row)

    def open_folder(self, path):
        try:
            open_path(path)
        except Exception as error:
            self.message('Ordner öffnen', str(error))

    def choose(self, title, pattern, callback):
        chooser = Gtk.FileChooserNative.new(title, self, Gtk.FileChooserAction.OPEN, 'Auswählen', 'Abbrechen')
        file_filter = Gtk.FileFilter()
        file_filter.add_pattern(pattern)
        chooser.add_filter(file_filter)
        def response(dialog, result):
            file = dialog.get_file()
            if result == Gtk.ResponseType.ACCEPT and file and file.get_path():
                callback(Path(file.get_path()))
            dialog.destroy()
        chooser.connect('response', response)
        chooser.show()

    def message(self, title, text, action=None):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, text=title, secondary_text=text,
                                   buttons=Gtk.ButtonsType.OK_CANCEL if action else Gtk.ButtonsType.OK)
        def response(widget, result):
            widget.destroy()
            if action and result == Gtk.ResponseType.OK:
                action()
        dialog.connect('response', response)
        dialog.present()

    def run(self, text, work):
        if self.busy:
            return
        self.busy = True
        self.tabs.set_sensitive(False)
        self.play.set_sensitive(False)
        self.spinner.start()
        self.status.set_text(text)
        def worker():
            try:
                with operation_lock(self.settings):
                    result = work()
                GLib.idle_add(self.complete, str(result or 'Fertig.'), False)
            except Exception as error:
                GLib.idle_add(self.complete, str(error), True)
        threading.Thread(target=worker, daemon=False).start()

    def complete(self, text, failed):
        self.busy = False
        self.tabs.set_sensitive(True)
        self.spinner.stop()
        self.status.set_text(text)
        self.refresh()
        if failed:
            self.message('Aktion nicht abgeschlossen', text)
        return False

    def progress(self, text):
        GLib.idle_add(self.status.set_text, text)

    def create_backup(self):
        result = BackupRepository(self.settings).create()
        return 'Backup gespeichert: ' + result.name

    def start_game(self):
        def work():
            if BackupRepository(self.settings).has_saves():
                BackupRepository(self.settings).create('vor-spielstart')
            requested_at = time.time()
            launch(self.settings)
            self.progress('Warte auf SMAPI und geladene Mods …')
            wait_for_smapi(self.settings, requested_at)
            return 'SMAPI läuft – Mods wurden geladen.'
        self.run('Spielstände sichern und Stardew Valley starten …', work)

    def selected(self):
        row = self.backup_list.get_selected_row()
        if row is None:
            self.message('Backup auswählen', 'Bitte zuerst einen Eintrag in der Liste auswählen.')
            return None
        return self.backups[row.get_index()]

    def restore(self):
        item = self.selected()
        if item:
            def work():
                safety = BackupRepository(self.settings).restore(item.path)
                return 'Spielstände wiederhergestellt.' + (' Sicherheitskopie: ' + safety.name if safety else '')
            self.message('Alle Spielstände wiederherstellen?',
                         f'{item.path.name}\n\nDer aktuelle Save-Ordner wird durch dieses Backup ersetzt. Vorher wird er gesichert. Bitte das Spiel schließen und die Steam-Cloud-Synchronisierung abwarten.',
                         lambda: self.run('Spielstände wiederherstellen …', work))

    def delete(self):
        item = self.selected()
        if item:
            self.message('Backup endgültig löschen?', item.path.name,
                         lambda: self.run('Backup löschen …', lambda: BackupRepository(self.settings).delete(item.path)))

    def confirm_pack(self, path):
        def work():
            if BackupRepository(self.settings).has_saves():
                BackupRepository(self.settings).create('vor-modpack-installation')
            old_cache = path.parent / (path.stem.replace(' ', '-') + '-install')
            provider = CurseForgeProvider(self.settings.cache / 'curseforge', old_cache if old_cache.is_dir() else None)
            previous = ModpackInstaller(self.settings, provider).install(path, self.progress)
            return f'Modpack installiert. Bisherige Mods: {previous}'
        self.message('Dieses Modpack installieren?', f'{path.name}\n\nAlle aktiven Mods werden ersetzt und vorher gesichert. Installiere nur Packs aus vertrauenswürdiger Quelle.',
                     lambda: self.run('Modpack vorbereiten …', work))

    def confirm_smapi(self, path):
        def work():
            if BackupRepository(self.settings).has_saves():
                BackupRepository(self.settings).create('vor-smapi-installation')
            install_smapi(self.settings, path, self.progress)
            return 'SMAPI installiert.'
        self.message('Offiziellen SMAPI-Installer ausführen?', f'{path.name}\n\nDer Installer richtet SMAPI im gewählten Spielordner ein. Verwende nur das offizielle ZIP von smapi.io.',
                     lambda: self.run('SMAPI installieren …', work))

    def save_settings(self):
        try:
            settings = Settings(*(Path(self.entries[key].get_text()).expanduser().absolute() for key in ('game', 'saves', 'data', 'cache')))
            if not (settings.game / 'Stardew Valley.dll').is_file():
                raise OperationError('In diesem Spielordner fehlt Stardew Valley.dll.')
            settings.save()
            self.settings = settings
            self.refresh()
            self.status.set_text('Ordner gespeichert.')
        except Exception as error:
            self.message('Einstellungen nicht gespeichert', str(error))

    def refresh(self):
        self.refresh_status()
        farms = [p.parent.name.rsplit('_', 1)[0] for p in self.settings.saves.glob('*/SaveGameInfo')]
        self.saves_label.set_text('Spielstände: ' + (', '.join(farms) if farms else 'Noch keine vorhanden'))
        self.backups = BackupRepository(self.settings).list()
        while child := self.backup_list.get_first_child():
            self.backup_list.remove(child)
        for item in self.backups:
            text = f'{datetime.fromtimestamp(item.modified):%d.%m.%Y · %H:%M}    {item.source}    {item.size / 1024**2:.1f} MB\n{item.path.name}'
            self.backup_list.append(label(text))
        if not self.backups:
            self.saves_label.set_text(self.saves_label.get_text() + '\nNoch keine Backups – mit „Jetzt sichern“ beginnen.')

    def refresh_status(self):
        try:
            running = game_running()
            installed = smapi_executable(self.settings.game).is_file()
            count = sum(1 for _ in (self.settings.game / 'Mods').rglob('manifest.json'))
            self.summary.set_text(f'{platform(self.settings.game).value}   ·   {"Spiel läuft" if running else "Bereit für dein Tal"}   ·   {"SMAPI installiert" if installed else "SMAPI fehlt"}   ·   {count} Mod-Manifeste')
            self.play.set_sensitive(not self.busy and not running and installed)
        except (OSError, OperationError) as error:
            self.summary.set_text(str(error))
            self.play.set_sensitive(False)
        return True

    def on_close(self, _window):
        if self.busy:
            self.message('Aktion läuft noch', 'Bitte die laufende Aktion abwarten, bevor du den Manager schließt.')
            return True
        return False


class Application(Gtk.Application):
    def __init__(self, settings):
        super().__init__(application_id='de.starmodvalley.Manager')
        self.settings = settings

    def do_activate(self):
        window = self.get_active_window() or Window(self, self.settings)
        window.present()


def run(settings):
    return Application(settings).run(None)
