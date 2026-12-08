"""Build an actual portable app when explicitly requested by release validation."""
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == 'win32' and os.environ.get('CAMPUS_BUILD_WINDOWS_APP') == '1',
                     'Set CAMPUS_BUILD_WINDOWS_APP=1 with an isolated CPython/PyInstaller environment')
class WindowsAppBuildTests(unittest.TestCase):
    def test_build_includes_private_runtime_without_local_data(self):
        # Catches missing runtime/Tk, console builds and accidental credential collection.
        with tempfile.TemporaryDirectory(prefix='campus-app-build-') as temporary:
            destination = Path(temporary) / 'release'
            completed = subprocess.run(
                [sys.executable, '-I', '-B', str(ROOT / 'tools/build_windows_app.py'),
                 '--output', str(destination)],
                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            path = next(destination.glob('*.zip'))
            self.assertTrue(path.is_file(), 'The portable app must be a separate Windows download')
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
                prefix = ''
                self.assertIn('校园网保活-版本2.exe', names,
                              'The executable must be at the archive root, not in another folder')
                binary = archive.read('校园网保活-版本2.exe')
                pe_offset = struct.unpack_from('<I', binary, 0x3C)[0]
                self.assertEqual(binary[pe_offset:pe_offset + 4], b'PE\0\0')
                subsystem = struct.unpack_from('<H', binary, pe_offset + 24 + 68)[0]
                self.assertEqual(subsystem, 2, 'Double-clicking must use the Windows GUI subsystem')
                self.assertTrue(any(name.startswith(prefix + '_internal/python') and name.endswith('.dll')
                                    for name in names), 'Bundle CPython; no installed Python is required')
                self.assertTrue(any(name.endswith('/_tkinter.pyd') for name in names))
                self.assertTrue(any('/_tcl_data/' in name for name in names))
                self.assertTrue(any('/_tk_data/' in name for name in names))
                self.assertIn(prefix + '使用说明.md', names)
                images = [name for name in names if '/assets/backgrounds/' in name]
                self.assertEqual(len(images), 9, 'All nine backgrounds must ship with the executable')
                for name in names:
                    parts = Path(name).parts
                    self.assertNotIn('data', parts)
                    self.assertNotIn('.git', parts)
                    self.assertNotIn('settings.json', parts)
                    self.assertNotIn('run_state.json', parts)
                    self.assertFalse(name.endswith(('.log', '.py')), name)


if __name__ == '__main__':
    unittest.main()
