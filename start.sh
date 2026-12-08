#!/bin/sh
set -eu
app_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -f "$app_dir/campus_linux.py" ]; then
    entry="$app_dir/campus_linux.py"
else
    entry="$app_dir/linux/campus_linux.py"
fi
if [ "$#" -eq 0 ]; then
    set -- install --desktop --open
fi
exec "${CAMPUS_PYTHON:-python3}" "$entry" "$@"
