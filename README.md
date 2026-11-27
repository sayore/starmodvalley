# StarModValley

Kleiner deutscher Desktop-Starter für Stardew Valley unter Linux: spielen,
CurseForge-Modpacks installieren und Spielstände sichern oder wiederherstellen.

## Starten

Im Anwendungsmenü **StarModValley** öffnen. Alternativ:

```sh
./start.sh
```

**Spielen · mit Backup** sichert zuerst alle vorhandenen Spielstände und startet
danach die konfigurierte SMAPI-Installation. **Linux und Windows/Proton werden
anhand der Spielinstallation unterschieden.** Proton verwendet seine eigenen Saves
im Steam-Kompatibilitätsverzeichnis. Der Manager wartet nach dem Start auf ein
frisches SMAPI-Log mit geladenen Mods und meldet einen Fehler, wenn dies ausbleibt.
Ohne vorhandene Saves ist ein erster Spielstart möglich. Steam sollte geöffnet sein.
Für Proton startet der Manager das Spiel über Steam; die unten beschriebene
Steam-Startoption ist dafür erforderlich. Falls bei Linux die Steam-Laufzeit neben
dem konfigurierten Spiel vorhanden ist, wird diese genutzt, sonst der native
SMAPI-Launcher. Das Spielverzeichnis wird in den Bibliothekssuchpfad aufgenommen.
Das Starter-Log liegt unter `~/.local/share/starmodvalley/launch.log`.
Auch der normale Steam-Spielstart funktioniert weiterhin, dann allerdings ohne
das zusätzliche Vorab-Backup dieses Managers.

## Installation des Managers

Voraussetzungen: Linux, Python ≥ 3.11, systemseitiges PyGObject (`gi`) und GTK 4,
`xdg-open` für Datei-/Ordnerlinks. Keine Python-Pakete aus Nachbarprojekten nötig.
GTK wird von der Linux-Distribution bereitgestellt; z. B. `python3-gi` und
`gir1.2-gtk-4.0` auf Debian/Ubuntu. Unter Arch Linux z. B. `python-gobject` und `gtk4`.

```sh
python3 install.py
```

Registriert ausschließlich `~/.local/share/applications/starmodvalley.desktop`.
Kein root, kein Autostart, kein Hintergrunddienst. Der Menüeintrag verweist auf
diesen Checkout. Nach Verschieben des Projekts `install.py` erneut ausführen.
Zum Deinstallieren den Menüeintrag entfernen; Spiel und Backups bleiben erhalten.
Alternativ lässt sich das Python-Paket als Wheel bauen/installieren; für die GUI
muss der verwendete Interpreter Zugriff auf das systemseitige `gi` haben.

## Backups

- **Jetzt sichern:** vollständiges ZIP aller Dateien im Save-Ordner plus SHA-256-Prüfsummen.
- **Wiederherstellen:** Backup prüfen, aktuellen Zustand zusätzlich sichern,
  dann den gesamten Save-Ordner ersetzen. Auch später hinzugekommene Farmen werden
  aus dem aktiven Ordner entfernt, bleiben aber in der Sicherheitskopie erhalten.
- Vorher Spiel beenden und Steam-Cloud-Synchronisierung abwarten. Steam Cloud kann
  danach einen Konflikt melden; dann bewusst den gewünschten lokalen Stand wählen.
- Automatische SMAPI-Backups aus `Spielordner/save-backups` erscheinen ebenfalls
  in der Liste und können wiederhergestellt, hier aber nicht gelöscht werden.
- Backups werden niemals automatisch ausgedünnt. **Löschen** entfernt nur ausgewählte
  eigene Backups nach Bestätigung. Backups liegen auf demselben Rechner; für Schutz
  vor Festplattenausfall den Backup-Ordner zusätzlich extern sichern.

Standardpfade:

| Inhalt | Ort |
|---|---|
| Einstellungen | `~/.config/starmodvalley/settings.json` |
| Spielstände | `~/.config/StardewValley/Saves` |
| Proton-Spielstände | `Steam/steamapps/compatdata/413150/pfx/drive_c/users/steamuser/AppData/Roaming/StardewValley/Saves` |
| Eigene Backups | `~/.local/share/starmodvalley/backups` |
| Download-Cache | `~/.cache/starmodvalley/curseforge` |
| Vorherige Mod-Ordner | `Spielordner/.starmodvalley-mod-backups/` |

Manager-Pfade beachten XDG-Verzeichnisse. Alle vier Ordner können in der Oberfläche
angepasst werden; sie dürfen nicht ineinander liegen. Ohne gespeicherte Einstellungen
wird der Save-Pfad passend zur erkannten Plattform gewählt. Explizit gespeicherte
Ordner werden nicht automatisch überschrieben; bei einem späteren Plattformwechsel
gegebenenfalls unter „Ordner & Diagnose“ anpassen.

## Modpacks und SMAPI

Eine `.cfmodpack`-Datei auswählen. Unterstützt werden Stardew-CurseForge-Packs
(`gameId: 669`) mit `overrides/mods/`. Die exakten Projekt-/Datei-IDs werden über
CurseForge aufgelöst, Größen und ZIP-CRC geprüft, und Archive sicher in einen
temporären Ordner entpackt. Der Austausch des gesamten `Mods`-Ordners erfolgt
erst nach vollständiger Vorbereitung. Frühere Mods und Einstellungen bleiben
im oben genannten Sicherungsordner. `ConsoleCommands` und `SaveBackup` von SMAPI
werden bei Bedarf übernommen. Kein automatisches Aktualisieren einzelner Mods.

Für Morning Dew kann ein neben dem Pack liegender Ordner
`Morning-Dew-2.2.6-install` als bestehender Download-Cache übernommen werden.
Er ist optional; das Programm funktioniert auch mit frischen Downloads.
Der öffentliche CurseForge-Web-Endpunkt kann sich ändern oder Downloads sperren;
die Installation bricht dann ab, ohne die aktiven Mods zu ersetzen.
Prüfsummen des Providers werden nicht angeboten: ZIP-CRC/Dateigröße prüfen
Transportintegrität, nicht die Vertrauenswürdigkeit des Mod-Codes.

SMAPI wird aus einem bewusst ausgewählten offiziellen `SMAPI-…-installer.zip`
eingerichtet. Unter Linux läuft der offizielle Installer. Für Proton wird entsprechend
der offiziellen manuellen Installationsanleitung das Windows-Payload entpackt und
die Spiel-Dependencies-Datei für SMAPI kopiert. Alle dabei ersetzten Dateien werden
unter `~/.local/share/starmodvalley/smapi-backups` gesichert. Nur vertrauenswürdige Packs/Installer
verwenden: Mods und der Installer können Code mit deinen Benutzerrechten ausführen.
Der [offizielle SMAPI-Installer](https://github.com/Pathoschild/SMAPI/blob/develop/src/SMAPI.Installer/assets/README.txt)
besitzt den Launcher-Lifecycle. Der Manager ersetzt diesen nicht durch einen eigenen
Mod-Loader. Vor SMAPI- und Modpack-Installationen sichert die Oberfläche vorhandene Saves.

### Steam mit Proton und Mods

Steam → Stardew Valley → Eigenschaften → Allgemein → Startoptionen:

```text
"/pfad/zu/starmodvalley/steam-launch.sh" %command%
```

Bei anderen Projektpfaden entsprechend anpassen. Der Adapter behält Steams Proton-
und Runtime-Argumente bei und ersetzt ausschließlich `Stardew Valley.exe` durch
`StardewModdingAPI.exe`. Er wertet keine Shell-Zeichen aus und startet bei fehlendem
SMAPI nicht still Vanilla. Die Dateien des Originalspiels bleiben unverändert.

Alternativ kann bei **vollständig beendetem Steam** genau die Stardew-Startoption
in der lokalen Steam-Konfiguration gesetzt werden:

```sh
python3 -m starmodvalley.steam_config /path/to/userdata/USER/config/localconfig.vdf "$PWD/steam-launch.sh"
```

Dabei wird die ursprüngliche Steam-Konfiguration gesichert; alle anderen Einstellungen
bleiben bytegleich. Danach Steam wieder starten. Zum Rückgängigmachen die Startoption
in Steam leeren. Der Menüeintrag dieses Managers startet stets die Oberfläche.

Manuelles Zurücksetzen eines Modpacks: Spiel und Manager schließen, aktuellen
`Mods`-Ordner zur Seite verschieben und den gewünschten gesicherten Mod-Ordner
wieder als `Mods` einsetzen. Keine zwei Ordner zusammenkopieren. Saves separat
passend zum Mod-Stand wiederherstellen. Eine Modpack-Installation verändert keine Saves.

## CLI und Entwicklung

```sh
./start.sh status
./start.sh backup
./start.sh play
python3 -m unittest discover -s tests -v
python3 -m tests.smoke_ui
python3 -m tests.smoke_pack '/path/Morning Dew-2.2.6.cfmodpack' '/path/Morning-Dew-2.2.6-install'
uvx mypy starmodvalley/archives.py starmodvalley/backups.py starmodvalley/installer.py starmodvalley/runtime.py starmodvalley/settings.py starmodvalley/__main__.py
uv build
```

Tests nutzen temporäre Ordner, inklusive Wiederherstellungs-Rollback und
Installations-Rollback. Der GUI-Smoke liest nur den tatsächlichen Installationsstatus.
Die GTK-Schicht wird zur Laufzeit geprüft; strikter Typcheck gilt für die Kernmodule.

## Ownership und Grenzen

Eigenständiges Projekt mit den Capabilities `stardew.game.launch`,
`stardew.modpack.install`, `stardew.save.backup`, `stardew.save.restore`.
Stardew besitzt die aktiven Saves, SMAPI den Mod-Loader, CurseForge die Mod-Versionen.
StarModValley besitzt nur seine Einstellungen, seinen Cache und eigene Backups.

`settings` beschreibt den lokalen Vertrag; `runtime` kontrolliert Prozess-/Dateisperren;
`archives` erzwingt Archivgrenzen; `backups` besitzt Save-Snapshots;
`installer` verwendet den CurseForge-Provider; `ui` komponiert diese Fähigkeiten.
Kernmodule importieren keine UI, fremde Source-Verzeichnisse oder Werk-Tools.
Die Desktop-App hat keine HTTP-Schnittstelle, Credentials oder Browser-Komponente.
Die lokale Betriebssystemidentität ist die Zugriffsgrenze. Operationen werden
prozessübergreifend gesperrt. Ein unabhängig in Steam gestartetes Spiel oder eine
Cloud-Synchronisierung kann nicht atomar mit diesem Manager gesperrt werden;
deshalb bei Installationen/Wiederherstellungen das Spiel geschlossen lassen.

## Lizenz

Veröffentlicht unter der [MIT-Lizenz](LICENSE).
