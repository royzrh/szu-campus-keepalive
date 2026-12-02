"""Execute panel behavior against controlled DOM and HTTP boundaries."""
from pathlib import Path
import shutil
import subprocess
import unittest


class PanelRuntimeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is needed for panel runtime checks')
    def test_initial_tabs_keyboard_independent_status_and_command_lock(self):
        result = subprocess.run(
            ['node', str(Path(__file__).with_name('panel_runtime.cjs'))],
            capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
