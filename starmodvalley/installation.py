"""Derive platform and save locations from the selected game installation."""
from enum import Enum
from pathlib import Path


class Platform(Enum):
    NATIVE = 'Linux'
    PROTON = 'Windows / Proton'


def platform(game: Path) -> Platform:
    # A surviving SMAPI binary is not evidence of the game's platform.
    if (game / 'Stardew Valley.exe').is_file() and not (game / 'Stardew Valley').is_file():
        return Platform.PROTON
    return Platform.NATIVE


def save_directory(game: Path) -> Path:
    if platform(game) is Platform.PROTON:
        return game.parent.parent / 'compatdata/413150/pfx/drive_c/users/steamuser/AppData/Roaming/StardewValley/Saves'
    return Path.home() / '.config/StardewValley/Saves'


def smapi_executable(game: Path) -> Path:
    return game / ('StardewModdingAPI.exe' if platform(game) is Platform.PROTON else 'StardewModdingAPI')
