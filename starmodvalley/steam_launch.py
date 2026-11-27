"""Steam command adapter. Preserve Proton/runtime arguments and replace only the game executable."""
import os
from pathlib import Path
import sys

from .settings import OperationError


def smapi_command(arguments: list[str]) -> list[str]:
    result = list(arguments)
    matches = [i for i, value in enumerate(result) if Path(value).name in {'Stardew Valley.exe', 'StardewValley'}]
    if len(matches) != 1:
        raise OperationError('Steam hat keinen eindeutigen Stardew-Spielstart übergeben.')
    index = matches[0]
    game = Path(result[index])
    target = game.with_name('StardewModdingAPI.exe') if game.suffix == '.exe' else game
    if not target.is_file():
        raise OperationError(f'Der passende SMAPI-Launcher fehlt: {target}')
    if game.suffix != '.exe' and 'StardewModdingAPI' not in game.read_text(errors='replace'):
        raise OperationError('Der Linux-Launcher startet kein SMAPI. Bitte SMAPI erneut installieren.')
    result[index] = str(target)
    return result


def main() -> None:
    try:
        command = smapi_command(sys.argv[1:])
        os.execvp(command[0], command)
    except (OperationError, OSError) as error:
        print(f'StarModValley: {error}', file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == '__main__':
    main()
