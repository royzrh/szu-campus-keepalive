"""Build the Linux download from an explicit file list."""
from __future__ import annotations

import argparse
import gzip
import io
from pathlib import Path
import re
import tarfile


ROOT = Path(__file__).resolve().parents[1]
VERSION = re.search(r"^__version__ = '([^']+)'", (ROOT / 'common/campus_core.py').read_text(encoding='utf-8'), re.M)[1]
FILES = {
    'start.sh': 'start.sh',
    'common/campus_core.py': 'campus_core.py',
    'common/campus_network.py': 'campus_network.py',
    'linux/campus_linux.py': 'campus_linux.py',
    'linux/auth_linux.py': 'auth_linux.py',
    'linux/platform_linux.py': 'platform_linux.py',
    'linux/desktop_linux.py': 'desktop_linux.py',
    'linux/requirements.txt': 'requirements.txt',
    'docs/linux.md': 'README.md',
    'linux/web/index.html': 'web/index.html',
    'linux/web/style.css': 'web/style.css',
    'linux/web/app.js': 'web/app.js',
}


def build_linux_package(destination, source=ROOT):
    destination, source = Path(destination), Path(source)
    destination.mkdir(parents=True, exist_ok=True)
    prefix = f'szu-campus-keepalive-{VERSION}-linux'
    path = destination / (prefix + '.tar.gz')
    with path.open('wb') as stream, gzip.GzipFile(fileobj=stream, mode='wb', mtime=0, filename='') as compressed:
        with tarfile.open(fileobj=compressed, mode='w') as archive:
            for original, target in FILES.items():
                data = (source / original).read_bytes()
                info = tarfile.TarInfo(target)
                info.size = len(data)
                info.mode = 0o755 if target.endswith('.sh') else 0o644
                archive.addfile(info, io.BytesIO(data))
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    path = build_linux_package(args.output)
    print(f'{path.name}: {path.stat().st_size} bytes')


if __name__ == '__main__':
    main()
