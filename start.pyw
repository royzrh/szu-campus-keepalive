"""Windows source entry; the portable download starts with the EXE."""
from pathlib import Path
import runpy
import sys

app_dir = Path(__file__).resolve().parent / 'outputs'
sys.path.insert(0, str(app_dir))
runpy.run_path(str(app_dir / 'campus_keepalive.py'), run_name='__main__')
