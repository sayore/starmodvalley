import argparse
import json
import time

from .backups import BackupRepository
from .runtime import game_running, launch, operation_lock, wait_for_smapi
from .installation import platform, smapi_executable
from .settings import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description='StarModValley – Desktop-Starter und Save-Backups')
    parser.add_argument('command', nargs='?', default='gui', choices=['gui', 'status', 'backup', 'play'])
    args = parser.parse_args()
    try:
        settings = Settings.load()
        if args.command == 'gui':
            from .ui import run
            raise SystemExit(run(settings))
        if args.command == 'status':
            print(json.dumps({'game': str(settings.game), 'saves': str(settings.saves),
                              'platform': platform(settings.game).value,
                              'smapi': smapi_executable(settings.game).is_file(),
                              'running': game_running(), 'backups': len(BackupRepository(settings).list())}, indent=2))
            return
        with operation_lock(settings):
            if args.command == 'backup':
                print(BackupRepository(settings).create())
            elif args.command == 'play':
                if BackupRepository(settings).has_saves():
                    BackupRepository(settings).create('vor-spielstart')
                requested_at = time.time()
                launch(settings)
                wait_for_smapi(settings, requested_at)
    except Exception as error:
        parser.exit(1, f'StarModValley: {error}\n')


if __name__ == '__main__':
    main()
