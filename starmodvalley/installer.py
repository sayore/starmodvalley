from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Callable
import urllib.parse
import urllib.request
import zipfile

from .archives import extract, safe_entries, MAX_ARCHIVE_BYTES
from .backups import stamp
from .runtime import require_stopped
from .settings import OperationError, Settings
from .installation import Platform, platform, smapi_executable

Progress = Callable[[str], None]


class CurseForgeProvider:
    """Resolve pinned public file IDs. No API key or credential storage."""
    def __init__(self, cache: Path, import_cache: Path | None = None) -> None:
        self.cache = cache
        self.import_cache = import_cache

    def download(self, url: str, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix('.partial')
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'StarModValley/0.1'})
            with urllib.request.urlopen(request, timeout=60) as response, partial.open('wb') as output:
                total = 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_ARCHIVE_BYTES:
                        raise OperationError('Download ist zu groß.')
                    output.write(chunk)
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)

    def fetch(self, reference: tuple[int, int]) -> Path:
        project, file_id = reference
        self.cache.mkdir(parents=True, exist_ok=True)
        meta = self.cache / f'{file_id}.json'
        archive_path = self.cache / f'{file_id}.zip'
        if self.import_cache:
            for target in (meta, archive_path):
                old = self.import_cache / target.name
                if old.is_file() and not target.exists():
                    shutil.copy2(old, target)
        if not meta.exists():
            self.download(f'https://www.curseforge.com/api/v1/mods/{project}/files/{file_id}', meta)
        info = json.loads(meta.read_text())['data']
        if info.get('projectId') != project or info.get('id') != file_id:
            raise OperationError(f'Falsche CurseForge-Metadaten für Datei {file_id}.')
        name, size = info['fileName'], info['fileLength']
        if not isinstance(name, str) or not isinstance(size, int) or size <= 0:
            raise OperationError('Ungültige Download-Metadaten.')
        if not archive_path.exists():
            url = f'https://edge.forgecdn.net/files/{file_id // 1000}/{file_id % 1000}/{urllib.parse.quote(name, safe="")}'
            self.download(url, archive_path)
        try:
            if archive_path.stat().st_size != size:
                raise OperationError(f'Downloadgröße stimmt nicht: {name}')
            with zipfile.ZipFile(archive_path) as archive:
                safe_entries(archive)
                if archive.testzip():
                    raise OperationError(f'Archiv ist beschädigt: {name}')
        except (OperationError, zipfile.BadZipFile):
            archive_path.unlink(missing_ok=True)
            raise
        return archive_path


class ModpackInstaller:
    def __init__(self, settings: Settings, provider: CurseForgeProvider) -> None:
        self.settings = settings
        self.provider = provider

    def install(self, pack: Path, progress: Progress) -> Path:
        require_stopped()
        game = self.settings.game
        if not smapi_executable(game).is_file():
            raise OperationError('Bitte zuerst SMAPI installieren.')
        mods = game / 'Mods'
        if mods.is_symlink():
            raise OperationError('Mods-Ordner darf kein symbolischer Link sein.')
        with zipfile.ZipFile(pack) as archive:
            safe_entries(archive)
            manifest = json.loads(archive.read('manifest.json'))
            if manifest.get('gameId') != 669 or manifest.get('manifestType') != 'modpack':
                raise OperationError('Kein Stardew-Valley-CurseForge-Modpack.')
            files = manifest.get('files')
            if not isinstance(files, list) or not files:
                raise OperationError('Das Modpack enthält keine Downloadliste.')
            references = []
            for entry in files:
                project, file_id = entry.get('projectID'), entry.get('fileID')
                if type(project) is not int or type(file_id) is not int or project <= 0 or file_id <= 0:
                    raise OperationError('Ungültige Mod-Referenz.')
                references.append((project, file_id))
            if len(references) != len(set(references)):
                raise OperationError('Doppelte Mod-Referenz.')
            overrides = manifest.get('overrides', 'overrides')
            if not isinstance(overrides, str) or overrides.strip('/') != overrides or '..' in overrides.split('/'):
                raise OperationError('Ungültiger Overrides-Pfad.')
            prefix = overrides + '/mods/'
            if any(n.startswith(overrides + '/') and not n.endswith('/') and not n.startswith(prefix) for n in archive.namelist()):
                raise OperationError('Dieses Pack verändert Dateien außerhalb von Mods; automatische Installation abgelehnt.')
        with tempfile.TemporaryDirectory(prefix='.starmodvalley-install-', dir=game) as temp:
            stage = Path(temp) / 'Mods'
            stage.mkdir()
            progress(f'Lade und prüfe {len(references)} Mod-Archive …')
            with ThreadPoolExecutor(max_workers=6) as pool:
                for index, archive_path in enumerate(pool.map(self.provider.fetch, references), start=1):
                    extract(archive_path, stage)
                    progress(f'Mods vorbereitet: {index} / {len(references)}')
            extract(pack, stage, prefix=prefix, overwrite=True)
            if not list(stage.rglob('manifest.json')):
                raise OperationError('Keine Mod-Manifeste gefunden.')
            for bundled in ('ConsoleCommands', 'SaveBackup'):
                if (mods / bundled).is_dir() and not (stage / bundled).exists():
                    shutil.copytree(mods / bundled, stage / bundled)
            (stage / '.starmodvalley-install.json').write_text(json.dumps({
                'name': manifest.get('name'), 'version': manifest.get('version'),
                'pack_sha256': hashlib.sha256(pack.read_bytes()).hexdigest(), 'files': references,
            }, indent=2))
            require_stopped()
            previous = game / '.starmodvalley-mod-backups' / stamp()
            previous.parent.mkdir(exist_ok=True)
            existed = mods.exists()
            if existed:
                mods.rename(previous)
            try:
                stage.rename(mods)
            except OSError:
                if existed:
                    previous.rename(mods)
                raise
        progress('Modpack vollständig installiert. Vorheriger Mods-Ordner bleibt erhalten.')
        return previous


def install_smapi(settings: Settings, archive: Path, progress: Progress) -> None:
    require_stopped()
    if not (settings.game / 'Stardew Valley.dll').is_file():
        raise OperationError('Kein gültiger Stardew-Valley-Spielordner.')
    settings.cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='smapi-', dir=settings.cache) as temp:
        stage = Path(temp)
        extract(archive, stage)
        if platform(settings.game) is Platform.PROTON:
            payloads = list(stage.glob('*/internal/windows/install.dat'))
            if len(payloads) != 1:
                raise OperationError('Kein offizielles Windows-SMAPI-Paket im Installer gefunden.')
            payload = stage / 'windows-payload'
            extract(payloads[0], payload)
            shutil.copy2(settings.game / 'Stardew Valley.deps.json', payload / 'StardewModdingAPI.deps.json')
            if not (payload / 'StardewModdingAPI.exe').is_file():
                raise OperationError('Der Windows-SMAPI-Launcher fehlt im Archiv.')
            progress('Installiere Windows-SMAPI für Proton …')
            backup = settings.data / 'smapi-backups' / stamp()
            files = [p.relative_to(payload) for p in payload.rglob('*') if p.is_file()]
            existed: set[Path] = set()
            for relative in files:
                target = settings.game / relative
                if target.is_symlink() or any(parent.is_symlink() for parent in target.parents if parent != settings.game.parent):
                    raise OperationError('SMAPI-Zieldateien dürfen keine symbolischen Links verwenden.')
                if target.is_file():
                    saved = backup / relative
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, saved)
                    existed.add(relative)
            backup.mkdir(parents=True, exist_ok=True)
            (backup / 'restore-manifest.json').write_text(json.dumps({
                'replaced': sorted(str(p) for p in existed),
                'added': sorted(str(p) for p in set(files) - existed),
            }, indent=2))
            require_stopped()
            changed: list[Path] = []
            try:
                for relative in files:
                    target = settings.game / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    changed.append(relative)
                    shutil.copy2(payload / relative, target)
            except OSError:
                for relative in reversed(changed):
                    target = settings.game / relative
                    if relative in existed:
                        shutil.copy2(backup / relative, target)
                    else:
                        target.unlink(missing_ok=True)
                raise
            progress('Windows-SMAPI installiert. Vorherige Dateien wurden gesichert.')
            return
        executables = list(stage.glob('*/internal/linux/SMAPI.Installer'))
        if len(executables) != 1:
            raise OperationError('Bitte das offizielle SMAPI-installer.zip auswählen (nicht double-zipped).')
        executable = executables[0]
        executable.chmod(0o755)
        progress('Der offizielle SMAPI-Installer wird ausgeführt …')
        require_stopped()
        settings.data.mkdir(parents=True, exist_ok=True)
        with (settings.data / 'smapi-install.log').open('w') as log:
            result = subprocess.run([str(executable), '--install', '--no-prompt', '--game-path', str(settings.game)],
                                    cwd=executable.parent, stdout=log, stderr=subprocess.STDOUT, timeout=180)
        if result.returncode or not (settings.game / 'StardewModdingAPI').is_file():
            raise OperationError(f'SMAPI-Installation fehlgeschlagen. Details: {settings.data / "smapi-install.log"}')
    progress('SMAPI installiert.')
