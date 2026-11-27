#!/usr/bin/env python3
"""Register the local checkout in the user's application menu, without root."""
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parent
subprocess.run(['/usr/bin/python3', '-c', 'import gi; gi.require_version("Gtk", "4.0"); from gi.repository import Gtk'], check=True)
launcher = root / 'start.sh'
launcher.chmod(0o755)
(root / 'steam-launch.sh').chmod(0o755)
applications = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'applications'
applications.mkdir(parents=True, exist_ok=True)
# Desktop Entry Exec has its own quoting, including literal percent escaping.
escaped = str(launcher).replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%')
entry = applications / 'starmodvalley.desktop'
entry.write_text(f'''[Desktop Entry]
Type=Application
Name=StarModValley
Comment=Stardew Valley starten, Mods installieren und Spielstände sichern
Exec="{escaped}"
Icon=applications-games
Terminal=false
Categories=Game;Utility;
StartupNotify=true
''')
print(f'Installiert: {entry}\nIm Anwendungsmenü nach StarModValley suchen.')
