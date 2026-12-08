"""Run the real downloaded executable with no Python installation on PATH.

Set CAMPUS_WINDOWS_APP_ZIP to the freshly built archive. Every GUI uses an empty,
unique profile and all registry writes target an independent temporary key.
"""
import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SYSTEM = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32'


@unittest.skipUnless(sys.platform == 'win32' and os.environ.get('CAMPUS_WINDOWS_APP_ZIP'),
                     'Set CAMPUS_WINDOWS_APP_ZIP to run the extracted Windows app')
class WindowsAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix='campus-executable-')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.base = Path(cls.temporary.name)
        cls.folder = cls.base / '校园网 & (便携测试) with spaces'
        with zipfile.ZipFile(os.environ['CAMPUS_WINDOWS_APP_ZIP']) as archive:
            cls.members = archive.namelist()
            archive.extractall(cls.folder)
        cls.exe = cls.folder / '校园网保活-版本2.exe'
        cls.user = ctypes.WinDLL('user32', use_last_error=True)
        cls.user.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
        cls.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        cls.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        cls.user.IsWindowVisible.argtypes = [wintypes.HWND]
        cls.user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        cls.user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

    def setUp(self):
        self.profile = self.base / ('独立设置 ' + uuid.uuid4().hex)
        self.env = dict(os.environ)
        for name in ('VIRTUAL_ENV', 'TCL_LIBRARY', 'TK_LIBRARY', 'CAMPUS_PYTHON'):
            self.env.pop(name, None)
        poison = self.base / 'missing Python installation'
        self.env.update(PATH=str(SYSTEM), PYTHONHOME=str(poison), PYTHONPATH=str(poison),
                        CONDA_PREFIX=str(poison), CONDA_DEFAULT_ENV='missing-conda')
        self.processes = []
        self.addCleanup(self.cleanup_processes)

    def cleanup_processes(self):
        for process in self.processes:
            if process.poll() is None:
                # WM_CLOSE targets only this test process's tray; it uses normal cleanup.
                for hwnd, kind, _ in self.windows(process.pid):
                    if kind.startswith('SZUCampusKeepalive2.TrayWindow'):
                        self.user.PostMessageW(hwnd, 0x10, 0, 0)
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=4)

    @classmethod
    def windows(cls, pid):
        found = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        @callback_type
        def collect(hwnd, parameter):
            owner = wintypes.DWORD()
            cls.user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid:
                name = ctypes.create_unicode_buffer(256)
                cls.user.GetClassNameW(hwnd, name, len(name))
                found.append((hwnd, name.value, bool(cls.user.IsWindowVisible(hwnd))))
            return True
        cls.user.EnumWindows(collect, 0)
        return found

    def launch(self, *arguments, command=None):
        process = subprocess.Popen(
            command or [str(self.exe), '--data-dir', str(self.profile), *arguments],
            cwd=self.base, env=self.env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.processes.append(process)
        return process

    def wait_for(self, check, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = check()
            if result:
                return result
            time.sleep(.05)
        logs = list(self.profile.glob('*.log')) if self.profile.exists() else []
        self.fail('Executable did not reach the expected state. ' +
                  '\n'.join(path.read_text(encoding='utf-8', errors='replace')[-4000:] for path in logs))

    def wait_gui(self, process):
        def visible_window():
            self.assertIsNone(process.poll(), 'The executable exited before creating its window')
            return next((hwnd for hwnd, name, visible in self.windows(process.pid)
                         if name == 'TkTopLevel' and visible), None)
        return self.wait_for(visible_window)

    def assert_no_console(self, process):
        # Observe from a detached process, so the test runner's own console is irrelevant.
        code = (
            'import ctypes,json,sys; '
            'k=ctypes.WinDLL("kernel32",use_last_error=True); '
            'k.FreeConsole(); '
            'ctypes.set_last_error(0); '
            'attached=bool(k.AttachConsole(int(sys.argv[1]))); '
            'error=ctypes.get_last_error(); '
            'k.FreeConsole() if attached else None; '
            'print(json.dumps({"attached":attached,"error":error}))'
        )
        observed = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(process.pid)],
                                  capture_output=True, text=True, timeout=5,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(observed.returncode, 0, observed.stderr)
        self.assertEqual(json.loads(observed.stdout), {'attached': False, 'error': 6},
                         'The GUI must not own or share a console (ERROR_INVALID_HANDLE expected)')

    def test_gui_starts_without_python_and_keeps_all_data_in_its_profile(self):
        # Missing Tk/runtime or using _internal/data breaks a user's extracted download.
        binary = self.exe.read_bytes()
        offset = struct.unpack_from('<I', binary, 0x3C)[0]
        self.assertEqual(struct.unpack_from('<H', binary, offset + 24 + 68)[0], 2,
                         'The executable must use the Windows GUI subsystem, without a terminal')
        process = self.launch()
        self.wait_gui(process)
        self.wait_for(lambda: (self.profile / 'keepalive.log').is_file())
        time.sleep(.5)
        self.assertIsNone(process.poll())
        self.assert_no_console(process)
        self.assertFalse(any(name == 'ConsoleWindowClass' for _, name, _ in self.windows(process.pid)))
        self.assertFalse((self.folder / 'data').exists())
        self.assertFalse((self.folder / '_internal' / 'data').exists())

    def test_download_has_runtime_and_instructions_without_private_files(self):
        for name in self.members:
            with self.subTest(member=name):
                self.assertFalse({'data', '.git', 'settings.json', 'run_state.json'} & set(Path(name).parts))
                self.assertFalse(name.endswith(('.log', '.py')))
        self.assertTrue((self.folder / '使用说明.md').is_file())
        metadata = json.loads((self.folder / 'BUILD-INFO.json').read_text(encoding='utf-8'))
        self.assertEqual(metadata['python_implementation'], 'CPython')
        self.assertTrue(list((self.folder / '_internal').glob('python3*.dll')))
        pictures = list((self.folder / '_internal' / 'assets' / 'backgrounds').glob('*'))
        self.assertEqual(len(pictures), 9)

    def test_default_status_result_uses_data_beside_executable(self):
        # --status never acquires the GUI mutex, so the real default profile is untouched.
        data = self.folder / 'data'
        data.mkdir()
        self.addCleanup(data.rmdir)
        settings = data / 'settings.json'
        settings.write_text('{invalid', encoding='utf-8')
        self.addCleanup(settings.unlink)
        result_file = data / 'status.json'
        self.addCleanup(lambda: result_file.unlink(missing_ok=True))
        process = subprocess.Popen([str(self.exe), '--status'], cwd=self.folder, env=self.env)
        self.processes.append(process)
        self.assertEqual(process.wait(timeout=10), 2)
        self.assertTrue(result_file.is_file())
        self.assertEqual(json.loads(result_file.read_text(encoding='utf-8'))['state'], 'error')
        self.assertFalse((self.folder / '_internal' / 'data').exists())

    def test_second_launch_restores_only_its_profile_and_exits(self):
        # A global mutex would silently route this isolated test to the user's app.
        main = self.launch()
        hwnd = self.wait_gui(main)
        self.user.PostMessageW(hwnd, 0x10, 0, 0)
        self.wait_for(lambda: not self.user.IsWindowVisible(hwnd))
        second = self.launch()
        self.assertEqual(second.wait(timeout=12), 0)
        self.wait_for(lambda: bool(self.user.IsWindowVisible(hwnd)))
        self.assertIsNone(main.poll())
        other = self.profile.with_name(self.profile.name + ' different')
        distinct = self.launch(command=[str(self.exe), '--data-dir', str(other)])
        self.wait_gui(distinct)
        self.assertIsNone(distinct.poll())

    def test_autostart_and_start_switches_run_without_a_terminal(self):
        for flag, text in (('--autostart', '随 Windows 登录自动启动'), ('--start', '立即开始保活')):
            with self.subTest(flag=flag):
                self.profile = self.base / ('启动选项 ' + uuid.uuid4().hex)
                process = self.launch(flag)
                self.wait_gui(process)
                def launched():
                    log = self.profile / 'keepalive.log'
                    return log.is_file() and text in log.read_text(encoding='utf-8')
                self.wait_for(launched)
                self.assertIsNone(process.poll())
                self.assert_no_console(process)

    def test_frozen_network_probe_returns_result_without_opening_gui(self):
        # Exercise both sides of the production IPC with the real windowed executable.
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, dict(self.headers)))
                self.send_response(204)
                self.end_headers()
            def log_message(self, *arguments):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        sys.path.insert(0, str(ROOT / 'outputs'))
        import campus_network as network
        endpoint = network.ProbeEndpoint(f'http://127.0.0.1:{server.server_port}/generate_204', 204, b'')
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', str(self.exe)), \
                patch.dict(os.environ, self.env, clear=True):
            result = network.probe_internet(threading.Event(), endpoints=[endpoint], timeout=4)
        self.assertEqual(result.state, 'online')
        self.assertEqual(len(seen), 1)
        self.assertNotIn('Cookie', seen[0][1])
        self.assertNotIn('Authorization', seen[0][1])
        self.assertFalse(self.profile.exists())

    def test_frozen_autostart_command_roundtrips_in_isolated_registry_and_launches(self):
        # The persisted command must remain executable after moving to a Unicode path.
        import winreg
        sys.path.insert(0, str(ROOT / 'outputs'))
        import campus_core as core
        original = core.DATA_DIR
        self.addCleanup(core.configure_data_dir, original)
        core.configure_data_dir(self.profile)
        with patch.object(sys, 'frozen', True, create=True):
            startup = core.AutoStart(executable=self.exe)
        key = r'Software\CampusPortableTests_' + uuid.uuid4().hex
        startup.KEY = key
        self.addCleanup(lambda: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key))
        startup.set_enabled(True)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            command, kind = winreg.QueryValueEx(handle, startup.NAME)
        self.assertEqual(kind, winreg.REG_SZ)
        self.assertEqual(startup.state(), 'enabled')
        self.assertNotIn('python', command.lower())
        self.assertNotIn('.py', command.lower())
        process = self.launch(command=command)
        self.wait_gui(process)
        self.wait_for(lambda: (self.profile / 'keepalive.log').is_file())
        startup.set_enabled(False)
        self.assertEqual(startup.state(), 'disabled')

    def test_status_error_is_reported_to_a_file_without_modal_or_network(self):
        self.profile.mkdir()
        (self.profile / 'settings.json').write_text('{invalid', encoding='utf-8')
        destination = self.profile / 'status result.json'
        process = self.launch('--status', '--output', str(destination))
        self.assertNotEqual(process.wait(timeout=10), 0)
        self.assertTrue(destination.is_file(), 'Windowed --status must have a usable result output')
        result = json.loads(destination.read_text(encoding='utf-8'))
        self.assertEqual(result['state'], 'error')
        self.assertTrue(result['message'])


if __name__ == '__main__':
    unittest.main()
