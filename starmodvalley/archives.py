from pathlib import Path, PurePosixPath
import shutil
import stat
import zipfile

from .settings import OperationError

MAX_ARCHIVE_BYTES = 8 * 1024**3
MAX_ENTRIES = 100000


def safe_entries(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES or sum(info.file_size for info in entries) > MAX_ARCHIVE_BYTES:
        raise OperationError('Archiv ist zu groß.')
    names: set[str] = set()
    for info in entries:
        path = PurePosixPath(info.filename)
        mode = info.external_attr >> 16
        if (not path.parts or path.is_absolute() or '..' in path.parts or '\\' in info.filename
                or ':' in path.parts[0] or stat.S_ISLNK(mode)
                or (stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR})):
            raise OperationError(f'Unsicherer Archivpfad: {info.filename}')
        normalized = str(path)
        if normalized in names:
            raise OperationError(f'Doppelter Archivpfad: {normalized}')
        names.add(normalized)
    return entries


def extract(archive_path: Path, target: Path, prefix: str = '', overwrite: bool = False) -> None:
    """Only extract into a private staging directory, never directly into a live game."""
    with zipfile.ZipFile(archive_path) as archive:
        for info in safe_entries(archive):
            if not info.filename.startswith(prefix):
                continue
            name = info.filename[len(prefix):]
            if not name:
                continue
            destination = target / name
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists() and not overwrite:
                with archive.open(info) as source:
                    if destination.read_bytes() == source.read():
                        continue
                raise OperationError(f'Mod-Dateikonflikt: {name}')
            with archive.open(info) as source, destination.open('wb') as output:
                shutil.copyfileobj(source, output)
            if info.external_attr >> 16 & 0o111:
                destination.chmod(0o755)
