"""Narrow adapter for one Steam launch-options field; all other bytes are preserved."""
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import sys

from .backups import stamp
from .settings import OperationError


@dataclass(frozen=True)
class AppBlock:
    end: int
    value_span: tuple[int, int] | None


def app_block(text: str) -> AppBlock:
    tokens = [m for m in re.finditer(r'//[^\n]*|"(?:\\.|[^"\\])*"|[{}]', text) if not m[0].startswith('//')]
    index = 0
    found: list[AppBlock] = []
    def walk(path: tuple[str, ...]) -> None:
        nonlocal index
        value_span = None
        while index < len(tokens) and tokens[index][0] != '}':
            key = tokens[index][0]
            index += 1
            if not key.startswith('"') or index >= len(tokens):
                raise OperationError('Unbekanntes Steam-Konfigurationsformat.')
            key = key[1:-1].lower()
            value = tokens[index]
            index += 1
            if value[0] == '{':
                walk((*path, key))
            elif not value[0].startswith('"'):
                raise OperationError('Ungültiger Steam-Konfigurationswert.')
            elif key == 'launchoptions':
                value_span = value.span()
        if path:
            if index >= len(tokens):
                raise OperationError('Unvollständige Steam-Konfiguration.')
            if path == ('userlocalconfigstore', 'software', 'valve', 'steam', 'apps', '413150'):
                found.append(AppBlock(tokens[index].start(), value_span))
            index += 1
    walk(())
    if len(found) != 1:
        raise OperationError('Stardew-Valley-Eintrag in Steam nicht eindeutig gefunden.')
    return found[0]


def with_launch_options(text: str, value: str) -> str:
    block = app_block(text)
    quoted = '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
    if block.value_span:
        start, end = block.value_span
        return text[:start] + quoted + text[end:]
    return text[:block.end] + '\t"LaunchOptions"\t\t' + quoted + '\n\t\t\t\t\t' + text[block.end:]


def configure(path: Path, wrapper: Path) -> Path:
    if subprocess.run(['pgrep', '-x', 'steam'], capture_output=True).returncode == 0:
        raise OperationError('Steam zuerst vollständig beenden, damit es die Änderung nicht überschreibt.')
    if not wrapper.is_file():
        raise OperationError('Steam-Startadapter fehlt.')
    original = path.read_text()
    value = '"' + str(wrapper).replace('"', '\\"') + '" %command%'
    updated = with_launch_options(original, value)
    backup = path.with_name(path.name + '.starmodvalley-' + stamp() + '.bak')
    shutil.copy2(path, backup)
    backup.chmod(0o600)
    temporary = path.with_suffix('.starmodvalley.tmp')
    temporary.touch(mode=0o600)
    temporary.write_text(updated)
    temporary.replace(path)
    return backup


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Usage: python -m starmodvalley.steam_config LOCALCONFIG WRAPPER')
    print('Steam-Startoption eingerichtet. Sicherung:', configure(Path(sys.argv[1]), Path(sys.argv[2])))
