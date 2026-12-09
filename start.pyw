"""Windows source entry; the portable download starts with the EXE."""
from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parent
app_dir = root / 'windows'
sys.path[:0] = [str(app_dir), str(root / 'common')]
runpy.run_path(str(app_dir / 'campus_keepalive.py'), run_name='__main__')
