"""Exercise the Linux download outside the checkout, without real login."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import build_linux_package as packaging


class LinuxPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='campus-packages-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.archive = packaging.build_linux_package(cls.directory / 'dist')
        cls.folder = cls.directory
        with tarfile.open(cls.archive) as archive:
            cls.contents = {item.name: archive.extractfile(item).read() for item in archive.getmembers()}
        for name, data in cls.contents.items():
            target = cls.directory / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

    def run_python(self, *arguments):
        env = dict(os.environ)
        env.pop('PYTHONPATH', None)
        env.pop('PYTHONHOME', None)
        env['PYTHONIOENCODING'] = 'utf-8'
        completed = subprocess.run([sys.executable, '-B', *map(str, arguments)],
                                   cwd=self.directory, env=env, capture_output=True,
                                   text=True, encoding='utf-8', timeout=20)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        return completed.stdout

    def test_default_build_only_produces_the_linux_download(self):
        # Run the release entry point; an extra Windows script archive is unwanted.
        with tempfile.TemporaryDirectory(prefix='campus-release-') as temporary:
            self.run_python(packaging.ROOT / 'tools/build_linux_package.py', '--output', temporary)
            self.assertEqual([path.name for path in Path(temporary).iterdir()],
                             [f'szu-campus-keepalive-{packaging.VERSION}-linux.tar.gz'])

    def test_contains_its_core_and_complete_web_interface(self):
        prefix = ''
        self.assertEqual({name.removeprefix(prefix) for name in self.contents}, {
            'campus_core.py', 'campus_linux.py', 'auth_linux.py', 'campus_network.py',
            'platform_linux.py', 'desktop_linux.py', 'requirements.txt',
            'README.md', 'start.sh', 'web/index.html', 'web/style.css', 'web/app.js',
        })

    def test_linux_start_file_is_at_root_and_executable(self):
        with tarfile.open(self.archive) as archive:
            self.assertIn('start.sh', archive.getnames(), 'Start file must be at the extraction root')
            self.assertEqual(archive.getmember('start.sh').mode & 0o111, 0o111)
        if sys.platform != 'win32':
            result = subprocess.run(['sh', str(self.folder / 'start.sh'), '--help'],
                                    cwd=self.directory.parent, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('portal-info', result.stdout)

    def test_shared_modules_match_current_source(self):
        for name in ('campus_core.py', 'campus_network.py'):
            with self.subTest(module=name):
                self.assertEqual((self.folder / name).read_bytes(),
                                 (packaging.ROOT / 'common' / name).read_bytes())

    def test_all_bundled_python_sources_compile(self):
        for name, data in self.contents.items():
            if name.endswith('.py'):
                with self.subTest(file=name):
                    compile(data, name, 'exec')

    def test_imports_use_bundled_modules_not_a_neighbouring_checkout(self):
        neighbour = self.directory / 'common'
        neighbour.mkdir(exist_ok=True)
        for name in ('campus_core.py', 'campus_network.py'):
            (neighbour / name).write_text('raise RuntimeError("wrong shared module")\n', encoding='utf-8')
        for module in ('campus_linux', 'auth_linux', 'platform_linux', 'desktop_linux'):
            with self.subTest(module=module):
                self.run_python('-c', (
                    'import importlib, sys; from pathlib import Path; '
                    'root = Path(sys.argv[1]); sys.path.insert(0, str(root)); '
                    'importlib.import_module(sys.argv[2]); import campus_core, campus_network; '
                    'assert Path(campus_core.__file__).parent == root; '
                    'assert Path(campus_network.__file__).parent == root; '
                    'import campus_linux; assert (campus_linux.WEB_DIR / "index.html").is_file()'
                ), self.folder, module)
        self.assertFalse((self.folder / 'data').exists())

    def test_command_help_runs_from_extracted_package(self):
        output = self.run_python(self.folder / 'campus_linux.py', '--help')
        self.assertIn('portal-info', output)
        self.assertIn('install', output)
        self.assertFalse((self.folder / 'data').exists())

    def test_private_files_and_unlisted_source_are_never_packaged(self):
        with tempfile.TemporaryDirectory(prefix='campus-source-') as temporary:
            source = Path(temporary) / 'source'
            for filename in packaging.FILES:
                target = source / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(packaging.ROOT / filename, target)
            for filename in ('windows/data/settings.json', 'windows/data/run_state.json',
                             'windows/data/keepalive.log', 'common/__pycache__/extra.pyc',
                             'linux/secret.key', 'linux/portal', 'linux/portal.rar',
                             'linux/.venv/fake', 'tests/private.txt', '.git/config', 'AGENTS.md'):
                target = source / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text('test-only excluded data', encoding='utf-8')
            actual = packaging.build_linux_package(Path(temporary) / 'dist', source=source)
            self.assertEqual(actual.read_bytes(), self.archive.read_bytes())


if __name__ == '__main__':
    unittest.main()
