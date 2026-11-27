from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import shutil
from pathlib import Path
import tempfile
import uuid
import zipfile

from .archives import extract, safe_entries
from .runtime import require_stopped
from .settings import OperationError, Settings


def stamp() -> str:
    return datetime.now().strftime('%Y-%m-%d_%H-%M-%S') + '-' + uuid.uuid4().hex[:6]


@dataclass(frozen=True)
class Backup:
    path: Path
    source: str
    modified: float
    size: int


class BackupRepository:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.data / 'backups'

    def list(self) -> list[Backup]:
        items: list[Backup] = []
        for root, source in [(self.root, 'StarModValley'), (self.settings.game / 'save-backups', 'SMAPI')]:
            if root.exists():
                items.extend(Backup(p, source, p.stat().st_mtime, p.stat().st_size) for p in root.glob('*.zip') if not p.is_symlink())
        return sorted(items, key=lambda item: item.modified, reverse=True)

    def has_saves(self) -> bool:
        return any((info.parent / info.parent.name).is_file() for info in self.settings.saves.glob('*/SaveGameInfo'))

    def create(self, reason: str = 'manuell', *, include_metadata_only: bool = False) -> Path:
        require_stopped()
        saves = self.settings.saves
        if not saves.is_dir() or not any(saves.iterdir()):
            raise OperationError('Noch keine Spielstände vorhanden.')
        if not include_metadata_only and not self.has_saves():
            raise OperationError('Keine vollständigen Spielstände gefunden. Vorhandene SMAPI-Backups können über Wiederherstellen zurückgeholt werden.')
        if saves.is_symlink():
            raise OperationError('Save-Ordner darf kein symbolischer Link sein.')
        self.root.mkdir(parents=True, exist_ok=True)
        destination = self.root / f'{stamp()}.zip'
        temporary = destination.with_suffix('.partial')
        hashes: dict[str, str] = {}
        try:
            with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(saves.rglob('*')):
                    if path.is_symlink():
                        raise OperationError('Symbolische Links in Spielständen werden nicht gesichert.')
                    if not path.is_file():
                        continue
                    before = path.stat()
                    data = path.read_bytes()
                    after = path.stat()
                    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
                        raise OperationError('Spielstand wurde während des Backups verändert. Bitte erneut versuchen.')
                    name = 'Saves/' + path.relative_to(saves).as_posix()
                    archive.writestr(name, data)
                    hashes[name] = hashlib.sha256(data).hexdigest()
                if not hashes:
                    raise OperationError('Keine Save-Dateien gefunden.')
                archive.writestr('starmodvalley.json', json.dumps({'version': 1, 'reason': reason, 'sha256': hashes}))
            require_stopped()
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        return destination

    def restore(self, selected: Path) -> Path | None:
        require_stopped()
        if selected not in [item.path for item in self.list()]:
            raise OperationError('Bitte ein Backup aus der Liste auswählen.')
        saves = self.settings.saves
        if saves.is_symlink():
            raise OperationError('Save-Ordner darf kein symbolischer Link sein.')
        saves.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.starmodvalley-', dir=saves.parent) as temp:
            stage = Path(temp) / 'stage'
            extract(selected, stage)
            with zipfile.ZipFile(selected) as archive:
                safe_entries(archive)
                if 'starmodvalley.json' in archive.namelist():
                    metadata = json.loads(archive.read('starmodvalley.json'))
                    expected = metadata['sha256']
                    actual = {n for n in archive.namelist() if n.startswith('Saves/') and not n.endswith('/')}
                    if set(expected) != actual or any(hashlib.sha256(archive.read(n)).hexdigest() != digest for n, digest in expected.items()):
                        raise OperationError('Backup-Prüfsumme ist ungültig.')
            source = stage / 'Saves' if (stage / 'Saves').is_dir() else stage
            farms = [p for p in source.iterdir() if p.is_dir() and (p / 'SaveGameInfo').is_file() and (p / p.name).is_file()]
            if not farms:
                raise OperationError('Das Archiv enthält keine gültigen Stardew-Spielstände.')
            safety = self.create('vor-wiederherstellung', include_metadata_only=True) if saves.exists() and any(saves.iterdir()) else None
            require_stopped()
            # Persistent sibling: even if both replacement and rollback fail,
            # temporary-directory cleanup must never discard the previous saves.
            old = saves.parent / ('.starmodvalley-before-restore-' + stamp())
            existed = saves.exists()
            if existed:
                saves.rename(old)
            try:
                source.rename(saves)
            except OSError:
                if existed:
                    old.rename(saves)
                raise
            if existed:
                shutil.rmtree(old)
        return safety

    def delete(self, selected: Path) -> None:
        if selected.parent != self.root or selected not in [item.path for item in self.list()]:
            raise OperationError('Nur eigene Backups können hier gelöscht werden. SMAPI-Backups bleiben erhalten.')
        selected.unlink()
