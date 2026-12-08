"""Build the portable Windows GUI with the current isolated CPython environment.

Install the pinned build tool with ``python -m pip install -r tools/windows-build-requirements.txt``
inside a clean ordinary CPython venv before invoking this script.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
VERSION = 2
APP_NAME = f'校园网保活-版本{VERSION}'
PACKAGE_NAME = f'szu-campus-keepalive-v{VERSION}-windows'


def build_windows_app(destination, source=ROOT):
    """Freeze only the allowlisted application in a fresh, disposable staging tree."""
    if sys.platform != 'win32':
        raise RuntimeError('The Windows executable must be built on Windows.')
    if platform.python_implementation() != 'CPython' or (Path(sys.base_prefix) / 'conda-meta').exists():
        raise RuntimeError('Use an isolated ordinary CPython venv, not Anaconda/Miniconda.')
    if sys.prefix == sys.base_prefix:
        raise RuntimeError('Create a clean CPython venv for the Windows build first.')
    if importlib.util.find_spec('PyInstaller') is None:
        raise RuntimeError('Install tools/windows-build-requirements.txt in this venv first.')
    source, destination = Path(source).resolve(), Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for name in ('PYTHONHOME', 'PYTHONPATH', 'CONDA_PREFIX', 'CONDA_DEFAULT_ENV', 'VIRTUAL_ENV'):
        env.pop(name, None)
    with tempfile.TemporaryDirectory(prefix='campus-freeze-') as temporary:
        stage = Path(temporary)
        inputs = stage / 'inputs'
        inputs.mkdir()
        filenames = ['campus_keepalive.py', 'campus_core.py', 'campus_tray.py', 'campus_network.py',
                     'campus_controls.py']
        if VERSION == 2:
            filenames.extend(('campus_background.py', 'campus_theme.py'))
        for filename in filenames:
            (inputs / filename).write_bytes((source / 'outputs' / filename).read_bytes())
        extra = []
        if VERSION == 2:
            assets = inputs / 'assets' / 'backgrounds'
            assets.mkdir(parents=True)
            for path in sorted((source / 'outputs' / 'assets' / 'backgrounds').iterdir()):
                if path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp'):
                    shutil.copy2(path, assets / path.name)
            extra = ['--add-data', str(assets) + ';assets/backgrounds']
        command = [
            sys.executable, '-I', '-B', '-m', 'PyInstaller',
            '--noconfirm', '--clean', '--onedir', '--windowed', '--noupx',
            '--name', APP_NAME, '--distpath', str(stage / 'dist'),
            '--workpath', str(stage / 'work'), '--specpath', str(stage),
            *extra,
            '--paths', str(inputs), str(inputs / 'campus_keepalive.py'),
        ]
        subprocess.run(command, cwd=stage, env=env, check=True)
        folder = stage / 'dist' / APP_NAME
        (folder / '使用说明.md').write_bytes((source / 'outputs' / '使用说明.md').read_bytes())
        import PyInstaller
        (folder / 'BUILD-INFO.json').write_text(json.dumps({
            'python_version': platform.python_version(),
            'python_implementation': platform.python_implementation(),
            'pyinstaller_version': PyInstaller.__version__,
            'architecture': platform.machine(),
            'layout': 'onedir',
            'console': False,
            'version': VERSION,
        }, indent=2) + '\n', encoding='utf-8')
        archive_path = destination / (PACKAGE_NAME + '.zip')
        with zipfile.ZipFile(archive_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(folder.rglob('*')):
                if path.is_file():
                    relative = path.relative_to(folder).as_posix()
                    info = zipfile.ZipInfo(relative, date_time=(2020, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                                     compresslevel=9)
    return archive_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    try:
        path = build_windows_app(args.output)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Windows app build failed: {error}\n')
    print(f'{path.name}: {path.stat().st_size} bytes')


if __name__ == '__main__':
    main()
