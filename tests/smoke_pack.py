"""Offline end-to-end installation into a disposable fake game."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import patch

from starmodvalley.installer import CurseForgeProvider, ModpackInstaller
from starmodvalley.settings import Settings

parser = argparse.ArgumentParser()
parser.add_argument('pack', type=Path)
parser.add_argument('cache', type=Path)
args = parser.parse_args()
with tempfile.TemporaryDirectory(prefix='starmodvalley-e2e-') as temp:
    root = Path(temp)
    settings = Settings(*(root / key for key in ('game', 'saves', 'data', 'cache')))
    settings.game.mkdir()
    (settings.game / 'StardewModdingAPI').touch()
    (settings.game / 'Mods').mkdir()
    (settings.game / 'Mods/previous.txt').write_text('keep me')
    provider = CurseForgeProvider(settings.cache, args.cache)
    with patch.object(provider, 'download', side_effect=AssertionError('Smoke must remain offline')):
        previous = ModpackInstaller(settings, provider).install(args.pack, lambda _message: None)
    assert (previous / 'previous.txt').read_text() == 'keep me'
    assert (settings.game / 'Mods/.starmodvalley-install.json').is_file()
    print('Real pack installed offline in isolated fixture:', len(list((settings.game / 'Mods').rglob('manifest.json'))), 'manifests; old Mods preserved.')
