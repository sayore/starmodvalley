from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import time
from typing import Iterator

from .settings import OperationError, Settings
from .installation import Platform, platform, smapi_executable


def game_running() -> bool:
    """Check executable names, not arbitrary command-line substrings."""
    for process in Path('/proc').iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            args = (process / 'cmdline').read_bytes().split(b'\0')
            if args and Path(os.fsdecode(args[0]).replace('\\', '/')).name in {
                'StardewModdingAPI', 'Stardew Valley', 'StardewValley',
                'StardewModdingAPI.exe', 'Stardew Valley.exe',
            }:
                return True
            if args and Path(os.fsdecode(args[0])).name == 'dotnet' and any(
                Path(os.fsdecode(arg)).name in {'StardewModdingAPI.dll', 'Stardew Valley.dll'} for arg in args[1:]
            ):
                return True
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError as error:
            raise OperationError('Spielstatus kann nicht sicher geprüft werden.') from error
    return False


def require_stopped() -> None:
    if game_running():
        raise OperationError('Bitte Stardew Valley zuerst schließen und die Steam-Cloud-Synchronisierung abwarten.')


@contextmanager
def operation_lock(settings: Settings) -> Iterator[None]:
    settings.validate()
    settings.data.mkdir(parents=True, exist_ok=True)
    with (settings.data / 'operation.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise OperationError('Eine andere StarModValley-Aktion läuft bereits.') from error
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def launch(settings: Settings) -> None:
    require_stopped()
    if not smapi_executable(settings.game).is_file():
        raise OperationError(f'SMAPI für {platform(settings.game).value} fehlt. Bitte SMAPI installieren.')
    if platform(settings.game) is Platform.PROTON:
        executable = shutil.which('steam')
        if not executable:
            raise OperationError('Steam wurde nicht gefunden.')
        subprocess.run([executable, '-applaunch', '413150'], check=True, timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    launcher = settings.game / 'StardewValley'
    if not launcher.is_file():
        raise OperationError('Der Linux-SMAPI-Launcher StardewValley fehlt. Bitte SMAPI erneut installieren.')
    if not os.access(launcher, os.X_OK):
        raise OperationError('Der Linux-SMAPI-Launcher ist nicht ausführbar.')
    # The actual configured game is launched in Steam's runtime; no second installation is selected.
    steam_root = settings.game.parent.parent.parent
    runtime = steam_root / 'ubuntu12_32/steam-runtime/run.sh'
    command = [str(settings.game / 'StardewValley'), '--use-current-shell']
    if runtime.is_file():
        command.insert(0, str(runtime))
    env = os.environ.copy()
    env['SteamAppId'] = '413150'
    env['SteamGameId'] = '413150'
    env['LD_LIBRARY_PATH'] = str(settings.game) + (':' + env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
    settings.data.mkdir(parents=True, exist_ok=True)
    with (settings.data / 'launch.log').open('w') as log:
        process = subprocess.Popen(command, cwd=settings.game, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            result = process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            return
        raise OperationError(f'Spielstart abgebrochen (Exit {result}). Details: {settings.data / "launch.log"}')


def wait_for_smapi(settings: Settings, requested_at: float, timeout: float = 60) -> None:
    """A spawned Steam process alone does not prove that the modded game started."""
    log = settings.saves.parent / 'ErrorLogs/SMAPI-latest.txt'
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if log.stat().st_mtime >= requested_at:
                text = log.read_text(errors='replace')
                if 'Loaded ' in text and ' mods:' in text:
                    return
        except FileNotFoundError:
            pass
        time.sleep(0.5)
    raise OperationError('SMAPI-Start nicht bestätigt. Bitte Steam-Startoptionen und das SMAPI-Log prüfen. Nicht erneut starten, solange das Spiel läuft.')


def open_path(path: Path) -> None:
    if not path.exists():
        raise OperationError(f'Noch nicht vorhanden: {path}')
    executable = shutil.which('xdg-open')
    if not executable:
        raise OperationError('xdg-open ist nicht installiert.')
    subprocess.Popen([executable, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
