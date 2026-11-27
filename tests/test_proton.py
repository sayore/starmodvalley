import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

from starmodvalley.installation import Platform, platform, save_directory, smapi_executable
from starmodvalley.installer import install_smapi
from starmodvalley.runtime import launch, wait_for_smapi
from starmodvalley.settings import Settings, OperationError
from starmodvalley.steam_launch import smapi_command
from starmodvalley.steam_config import with_launch_options, app_block


class ProtonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / 'steamapps/common/Stardew Valley'
        self.game.mkdir(parents=True)
        (self.game / 'Stardew Valley.exe').touch()
        (self.game / 'StardewModdingAPI').touch()  # stale Linux binary
        self.settings = Settings(self.game, save_directory(self.game), self.root / 'data', self.root / 'cache')

    def test_windows_install_detected_despite_stale_linux_smapi(self):
        self.assertEqual(platform(self.game), Platform.PROTON)
        self.assertEqual(smapi_executable(self.game).name, 'StardewModdingAPI.exe')
        self.assertIn('compatdata/413150/pfx', str(self.settings.saves))

    def test_native_game_uses_native_saves(self):
        (self.game / 'Stardew Valley').touch()
        self.assertEqual(platform(self.game), Platform.NATIVE)
        self.assertEqual(save_directory(self.game), Path.home() / '.config/StardewValley/Saves')

    def test_missing_windows_smapi_rejected(self):
        with patch('starmodvalley.runtime.game_running', return_value=False), self.assertRaises(OperationError):
            launch(self.settings)

    def test_proton_launch_uses_steam(self):
        (self.game / 'StardewModdingAPI.exe').touch()
        with patch('starmodvalley.runtime.game_running', return_value=False), patch('starmodvalley.runtime.shutil.which', return_value='/usr/bin/steam'), patch('starmodvalley.runtime.subprocess.run') as run:
            launch(self.settings)
        self.assertEqual(run.call_args.args[0], ['/usr/bin/steam', '-applaunch', '413150'])

    def test_missing_native_launcher_is_not_reported_as_started(self):
        (self.game / 'Stardew Valley').touch()
        (self.game / 'StardewValley-original').touch()
        with patch('starmodvalley.runtime.game_running', return_value=False), self.assertRaises(OperationError):
            launch(self.settings)

    def test_adapter_preserves_proton_and_reaper_arguments(self):
        (self.game / 'StardewModdingAPI.exe').touch()
        args = ['/steam/reaper', 'SteamLaunch', 'AppId=413150', '--', '/proton', 'waitforexitandrun', str(self.game / 'Stardew Valley.exe')]
        changed = smapi_command(args)
        self.assertEqual(changed[:-1], args[:-1])
        self.assertEqual(changed[-1], str(self.game / 'StardewModdingAPI.exe'))

    def test_adapter_fails_closed_without_smapi(self):
        with self.assertRaises(OperationError):
            smapi_command(['/proton', 'run', str(self.game / 'Stardew Valley.exe')])

    def test_adapter_rejects_ambiguous_game_arguments(self):
        (self.game / 'StardewModdingAPI.exe').touch()
        with self.assertRaises(OperationError):
            smapi_command([str(self.game / 'Stardew Valley.exe')] * 2)

    def test_smapi_start_requires_new_log(self):
        log = self.settings.saves.parent / 'ErrorLogs/SMAPI-latest.txt'
        log.parent.mkdir(parents=True)
        log.write_text('[SMAPI] Loaded 27 mods:\n')
        wait_for_smapi(self.settings, 0, timeout=1)
        with self.assertRaises(OperationError):
            wait_for_smapi(self.settings, log.stat().st_mtime + 999, timeout=0.01)

    def test_windows_smapi_install_preserves_saves_and_backs_up_replaced_files(self):
        (self.game / 'Stardew Valley.dll').write_text('game')
        (self.game / 'Stardew Valley.deps.json').write_text('windows dependencies')
        (self.game / 'StardewModdingAPI.dll').write_text('old Linux SMAPI')
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as payload:
            payload.writestr('StardewModdingAPI.exe', 'windows executable')
            payload.writestr('StardewModdingAPI.dll', 'windows SMAPI')
        archive = self.root / 'SMAPI.zip'
        with zipfile.ZipFile(archive, 'w') as outer:
            outer.writestr('SMAPI installer/internal/windows/install.dat', buffer.getvalue())
        with patch('starmodvalley.runtime.game_running', return_value=False):
            install_smapi(self.settings, archive, lambda _text: None)
        self.assertEqual((self.game / 'StardewModdingAPI.deps.json').read_text(), 'windows dependencies')
        backups = list((self.settings.data / 'smapi-backups').glob('*/StardewModdingAPI.dll'))
        self.assertEqual(backups[0].read_text(), 'old Linux SMAPI')
        self.assertFalse(self.settings.saves.exists())


class SteamConfigTests(unittest.TestCase):
    def test_only_launch_options_changed(self):
        text = '"UserLocalConfigStore" { "unrelated" "keep" "Software" { "Valve" { "Steam" { "apps" { "413150" { "other" "value" "LaunchOptions" "old" } "42" { "LaunchOptions" "unchanged" } } } } } }'
        expected = text.replace('"LaunchOptions" "old"', '"LaunchOptions" "new"')
        self.assertEqual(with_launch_options(text, 'new'), expected)

    def test_missing_field_inserted_and_idempotent(self):
        text = '"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "apps" { "413150" { "tag" "x" } } } } } }'
        updated = with_launch_options(text, '"/path with spaces/adapter" %command%')
        self.assertIsNotNone(app_block(updated).value_span)
        self.assertEqual(with_launch_options(updated, '"/path with spaces/adapter" %command%'), updated)

    def test_unrelated_app_id_not_modified(self):
        with self.assertRaises(OperationError):
            with_launch_options('"Other" { "413150" { "LaunchOptions" "keep" } }', 'new')

    def test_braces_in_values_and_comments_are_not_structure(self):
        text = '// { comment\n"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "apps" { "413150" { "note" "{ \\" }" } } } } } }'
        self.assertIsNotNone(app_block(with_launch_options(text, 'adapter')).value_span)
