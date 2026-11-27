import ast
import json
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from starmodvalley.archives import extract
from starmodvalley.backups import BackupRepository
from starmodvalley.installer import CurseForgeProvider, ModpackInstaller
from starmodvalley.runtime import operation_lock, launch
from starmodvalley.settings import OperationError, Settings


class OperationsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.settings = Settings(*(self.root / key for key in ('game', 'saves', 'data', 'cache')))
        self.settings.game.mkdir()
        self.farm = self.settings.saves / 'Farm_123'
        self.farm.mkdir(parents=True)
        (self.farm / 'Farm_123').write_text('original save')
        (self.farm / 'SaveGameInfo').write_text('original info')
        self.repo = BackupRepository(self.settings)
        self.running = patch('starmodvalley.runtime.game_running', return_value=False)
        self.running.start()
        self.addCleanup(self.running.stop)

    def zip(self, name, files):
        path = self.root / name
        with zipfile.ZipFile(path, 'w') as archive:
            for key, content in files.items():
                archive.writestr(key, content)
        return path

    def test_backup_restore_and_pre_restore_backup(self):
        first = self.repo.create()
        (self.farm / 'Farm_123').write_text('new progress')
        extra = self.settings.saves / 'new-file'
        extra.write_text('extra')
        safety = self.repo.restore(first)
        self.assertEqual((self.farm / 'Farm_123').read_text(), 'original save')
        self.assertFalse(extra.exists())
        with zipfile.ZipFile(safety) as archive:
            self.assertEqual(archive.read('Saves/Farm_123/Farm_123'), b'new progress')

    def test_smapi_archive_layout_supported(self):
        root = self.settings.game / 'save-backups'
        root.mkdir()
        backup = self.zip('smapi.zip', {'Farm_123/Farm_123': 'smapi save', 'Farm_123/SaveGameInfo': 'info'})
        backup.rename(root / backup.name)
        self.repo.restore(root / backup.name)
        self.assertEqual((self.farm / 'Farm_123').read_text(), 'smapi save')

    def test_restore_rolls_back_when_swap_fails(self):
        backup = self.repo.create()
        original_rename = Path.rename
        def rename(source, target):
            if source.name == 'Saves' and source.parent.name == 'stage':
                raise OSError('simulated disk error')
            return original_rename(source, target)
        with patch.object(Path, 'rename', rename), self.assertRaises(OSError):
            self.repo.restore(backup)
        self.assertEqual((self.farm / 'Farm_123').read_text(), 'original save')

    def test_tampered_backup_does_not_touch_saves(self):
        backup = self.repo.create()
        with zipfile.ZipFile(backup) as archive:
            content = {name: archive.read(name) for name in archive.namelist()}
        content['Saves/Farm_123/Farm_123'] = b'changed'
        self.zip('tampered.zip', content).replace(backup)
        with self.assertRaises(OperationError):
            self.repo.restore(backup)
        self.assertEqual((self.farm / 'Farm_123').read_text(), 'original save')

    def test_restore_preserves_old_directory_if_rollback_also_fails(self):
        backup = self.repo.create()
        original = Path.rename
        def rename(source, target):
            if target == self.settings.saves:
                raise OSError('simulated persistent disk failure')
            return original(source, target)
        with patch.object(Path, 'rename', rename), self.assertRaises(OSError):
            self.repo.restore(backup)
        previous = list(self.settings.saves.parent.glob('.starmodvalley-before-restore-*'))
        self.assertEqual(len(previous), 1)
        self.assertEqual((previous[0] / 'Farm_123/Farm_123').read_text(), 'original save')

    def test_invalid_save_archive_rejected_before_backup_or_replacement(self):
        self.repo.root.mkdir(parents=True)
        backup = self.zip('bad.zip', {'Saves/unrelated.txt': 'not a save'})
        backup.rename(self.repo.root / backup.name)
        with self.assertRaises(OperationError):
            self.repo.restore(self.repo.root / backup.name)
        self.assertEqual(len(self.repo.list()), 1)

    def test_running_game_blocks_backup_and_restore(self):
        backup = self.repo.create()
        with patch('starmodvalley.runtime.game_running', return_value=True):
            with self.assertRaises(OperationError):
                self.repo.create()
            with self.assertRaises(OperationError):
                self.repo.restore(backup)

    def test_symlink_save_refused(self):
        (self.farm / 'link').symlink_to('/etc/passwd')
        with self.assertRaises(OperationError):
            self.repo.create()
        self.assertEqual(self.repo.list(), [])

    def test_empty_saves_refused(self):
        for p in self.farm.iterdir():
            p.unlink()
        with self.assertRaises(OperationError):
            self.repo.create()

    def test_steam_metadata_only_is_not_a_save_backup(self):
        for p in self.farm.iterdir():
            p.unlink()
        (self.settings.saves / 'steam_autocloud.vdf').write_text('metadata')
        self.assertFalse(self.repo.has_saves())
        with self.assertRaises(OperationError):
            self.repo.create()

    def test_restore_works_when_only_steam_metadata_remains(self):
        backup = self.repo.create()
        for p in self.farm.iterdir():
            p.unlink()
        (self.settings.saves / 'steam_autocloud.vdf').write_text('metadata')
        self.repo.restore(backup)
        self.assertTrue(self.repo.has_saves())

    def test_delete_only_own_backup(self):
        backup = self.repo.create()
        self.repo.delete(backup)
        self.assertFalse(backup.exists())
        root = self.settings.game / 'save-backups'
        root.mkdir()
        other = self.zip('external.zip', {'x': 'y'})
        other.rename(root / other.name)
        with self.assertRaises(OperationError):
            self.repo.delete(root / other.name)
        self.assertTrue((root / other.name).exists())

    def test_path_traversal_and_absolute_paths_refused(self):
        for name in ['../escaped', '/absolute', 'C:/file', 'dir\\file']:
            with self.subTest(name=name):
                archive = self.zip('bad.zip', {name: 'bad'})
                with self.assertRaises(OperationError):
                    extract(archive, self.root / 'extract')

    def test_zip_symlink_refused(self):
        archive_path = self.root / 'link.zip'
        with zipfile.ZipFile(archive_path, 'w') as archive:
            info = zipfile.ZipInfo('link')
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, '/etc/passwd')
        with self.assertRaises(OperationError):
            extract(archive_path, self.root / 'extract')

    def test_archive_conflict_refused(self):
        one = self.zip('one.zip', {'Mod/a': 'one'})
        two = self.zip('two.zip', {'Mod/a': 'two'})
        extract(one, self.root / 'stage')
        with self.assertRaises(OperationError):
            extract(two, self.root / 'stage')

    def test_nested_settings_refused(self):
        settings = Settings(self.settings.game, self.settings.saves, self.settings.saves / 'backups', self.settings.cache)
        with self.assertRaises(OperationError):
            settings.validate()

    def test_concurrent_operation_refused(self):
        with operation_lock(self.settings):
            with self.assertRaises(OperationError):
                with operation_lock(self.settings):
                    pass

    def setup_pack(self):
        (self.settings.game / 'StardewModdingAPI').touch()
        mods = self.settings.game / 'Mods'
        mods.mkdir()
        (mods / 'old.txt').write_text('old')
        (mods / 'SaveBackup').mkdir()
        (mods / 'SaveBackup/manifest.json').write_text('{}')
        archive = self.zip('mod.zip', {'NewMod/manifest.json': '{}', 'NewMod/config.json': 'default'})
        self.settings.cache.mkdir()
        archive.rename(self.settings.cache / '1234.zip')
        (self.settings.cache / '1234.json').write_text(json.dumps({'data': {
            'id': 1234, 'projectId': 42, 'fileName': 'mod.zip', 'fileLength': (self.settings.cache / '1234.zip').stat().st_size,
        }}))
        manifest = {'gameId': 669, 'manifestType': 'modpack', 'name': 'Test', 'version': '1',
                    'files': [{'projectID': 42, 'fileID': 1234}]}
        pack = self.zip('pack.cfmodpack', {'manifest.json': json.dumps(manifest), 'overrides/mods/NewMod/config.json': 'pack config'})
        return pack, ModpackInstaller(self.settings, CurseForgeProvider(self.settings.cache))

    def test_offline_install_preserves_old_mods_and_bundled_backup(self):
        pack, installer = self.setup_pack()
        old = installer.install(pack, lambda _message: None)
        mods = self.settings.game / 'Mods'
        self.assertEqual((old / 'old.txt').read_text(), 'old')
        self.assertFalse((mods / 'old.txt').exists())
        self.assertEqual((mods / 'NewMod/config.json').read_text(), 'pack config')
        self.assertTrue((mods / 'SaveBackup/manifest.json').exists())

    def test_failed_download_keeps_active_mods(self):
        pack, installer = self.setup_pack()
        with patch.object(installer.provider, 'fetch', side_effect=OperationError('offline')):
            with self.assertRaises(OperationError):
                installer.install(pack, lambda _message: None)
        self.assertEqual((self.settings.game / 'Mods/old.txt').read_text(), 'old')

    def test_install_swap_failure_rolls_back(self):
        pack, installer = self.setup_pack()
        original = Path.rename
        def rename(source, target):
            if source.parent.name.startswith('.starmodvalley-install-'):
                raise OSError('simulated failure')
            return original(source, target)
        with patch.object(Path, 'rename', rename), self.assertRaises(OSError):
            installer.install(pack, lambda _message: None)
        self.assertEqual((self.settings.game / 'Mods/old.txt').read_text(), 'old')

    def test_bad_download_size_refused(self):
        pack, installer = self.setup_pack()
        (self.settings.cache / '1234.zip').write_bytes(b'corrupt')
        with self.assertRaises(OperationError):
            installer.install(pack, lambda _message: None)
        self.assertTrue((self.settings.game / 'Mods/old.txt').exists())

    def test_launch_uses_selected_game_without_shell(self):
        (self.settings.game / 'StardewModdingAPI').touch()
        (self.settings.game / 'StardewValley-original').touch()
        launcher = self.settings.game / 'StardewValley'
        launcher.write_text('#!/bin/sh\nexec ./StardewModdingAPI\n')
        launcher.chmod(0o755)
        with patch('starmodvalley.runtime.subprocess.Popen') as popen:
            popen.return_value.wait.side_effect = subprocess.TimeoutExpired('game', 1)
            launch(self.settings)
        args, kwargs = popen.call_args
        self.assertIn(str(self.settings.game / 'StardewValley'), args[0])
        self.assertEqual(kwargs['cwd'], self.settings.game)
        self.assertFalse(kwargs.get('shell', False))

    def test_domain_has_no_ui_or_external_project_imports(self):
        root = Path(__file__).parents[1] / 'starmodvalley'
        for name in ['archives', 'backups', 'runtime', 'installer', 'settings']:
            tree = ast.parse((root / f'{name}.py').read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertLessEqual(node.level, 1)
                    self.assertNotIn(node.module, ['ui', 'gi', 'tkinter'])
                if isinstance(node, ast.Import):
                    self.assertFalse(any(alias.name in ['gi', 'tkinter'] for alias in node.names))


if __name__ == '__main__':
    unittest.main()
