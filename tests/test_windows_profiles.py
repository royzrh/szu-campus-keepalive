"""Separate data directories must not restore or overwrite another running app."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'outputs'))
import campus_core as core


@unittest.skipUnless(os.name == 'nt', 'Windows profile and startup behavior')
class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='campus-profile-')
        self.root = Path(self.temporary.name)
        self.original = core.DATA_DIR

    def tearDown(self):
        core.configure_data_dir(self.original)
        self.temporary.cleanup()

    def test_settings_and_saved_switch_follow_selected_directory(self):
        first, second = self.root / '第一份 配置', self.root / '第二份 配置'
        core.configure_data_dir(first)
        core.SettingsStore().save(core.Settings('test-user', 'test-password', 2))
        core.RunStateStore().save(False)
        core.configure_data_dir(second)
        self.assertEqual(core.SettingsStore().load().username, '')
        self.assertTrue(core.RunStateStore().load())
        core.configure_data_dir(first)
        self.assertEqual(core.SettingsStore().load().password, 'test-password')
        self.assertFalse(core.RunStateStore().load())
        self.assertNotIn('test-password', (first / 'settings.json').read_text())

    def test_frozen_startup_uses_executable_and_selected_data_directory(self):
        executable = self.root / '中文 程序' / '校园网保活.exe'
        executable.parent.mkdir()
        executable.touch()
        profile = self.root / '独立配置'
        core.configure_data_dir(profile)
        with patch.object(sys, 'frozen', True, create=True):
            startup = core.AutoStart(executable=executable)
        # Windows runners can expose TEMP through an 8.3 path. The saved
        # command uses the same directory's resolved spelling.
        self.assertEqual(startup.command, subprocess.list2cmdline([
            str(executable), '--autostart', '--data-dir', str(profile.resolve())]))
        self.assertEqual(startup.required_files, [executable])
        self.assertNotEqual(startup.NAME, 'SZUCampusKeepalive')

    def test_same_profile_reuses_instance_but_different_profile_does_not(self):
        locks = []
        try:
            core.configure_data_dir(self.root / 'first')
            locks.append(core.SingleInstance())
            locks.append(core.SingleInstance())
            self.assertFalse(locks[0].already_running)
            self.assertTrue(locks[1].already_running)
            core.configure_data_dir(self.root / 'second')
            locks.append(core.SingleInstance())
            self.assertFalse(locks[2].already_running)
        finally:
            for lock in locks:
                lock.close()

    def test_tray_and_startup_use_the_same_profile_identity(self):
        import campus_tray
        try:
            core.configure_data_dir(self.root / 'first')
            campus_tray.configure_profile(core.DATA_DIR)
            first = (campus_tray.WINDOW_CLASS, campus_tray.WINDOW_TITLE, core.AutoStart().NAME)
            core.configure_data_dir(self.root / 'second')
            campus_tray.configure_profile(core.DATA_DIR)
            second = (campus_tray.WINDOW_CLASS, campus_tray.WINDOW_TITLE, core.AutoStart().NAME)
            self.assertTrue(all(a != b for a, b in zip(first, second)))
            core.configure_data_dir(None)
            campus_tray.configure_profile(core.DATA_DIR)
            self.assertEqual(campus_tray.WINDOW_CLASS, 'SZUCampusKeepalive.TrayWindow')
            self.assertEqual(core.AutoStart().NAME, 'SZUCampusKeepalive')
        finally:
            core.configure_data_dir(self.original)
            campus_tray.configure_profile(core.DATA_DIR)


if __name__ == '__main__':
    unittest.main()
