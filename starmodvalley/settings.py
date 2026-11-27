from dataclasses import dataclass
import json
import os
from pathlib import Path

from .installation import save_directory


class OperationError(Exception):
    """An expected, actionable failure for the desktop user."""


def config_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "starmodvalley/settings.json"


@dataclass(frozen=True)
class Settings:
    game: Path
    saves: Path
    data: Path
    cache: Path

    @classmethod
    def defaults(cls) -> "Settings":
        home = Path.home()
        game = home / ".local/share/Steam/steamapps/common/Stardew Valley"
        return cls(
            game,
            save_directory(game),
            Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")) / "starmodvalley",
            Path(os.environ.get("XDG_CACHE_HOME", home / ".cache")) / "starmodvalley",
        )

    @classmethod
    def load(cls) -> "Settings":
        path = config_file()
        if not path.exists():
            return cls.defaults()
        try:
            raw = json.loads(path.read_text())
            settings = cls(*(Path(raw[key]).expanduser().absolute() for key in ("game", "saves", "data", "cache")))
            settings.validate()
            return settings
        except (ValueError, KeyError, TypeError) as error:
            raise OperationError(f"Ungültige Einstellungen: {path}") from error

    def validate(self) -> None:
        paths = [self.game.resolve(), self.saves.resolve(), self.data.resolve(), self.cache.resolve()]
        for index, path in enumerate(paths):
            if path == Path('/'):
                raise OperationError("Das Wurzelverzeichnis ist kein gültiger Zielordner.")
            for other in paths[index + 1:]:
                if path == other or path in other.parents or other in path.parents:
                    raise OperationError("Spiel-, Save-, Daten- und Cache-Ordner müssen getrennt sein.")

    def save(self) -> None:
        self.validate()
        path = config_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps({key: str(getattr(self, key)) for key in ("game", "saves", "data", "cache")}, indent=2))
        temp.replace(path)
