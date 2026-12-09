#!/bin/sh
set -eu
app_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -f "$app_dir/campus_linux.py" ]; then
    # Extracted Linux package: its files sit beside this script.
    entry="$app_dir/campus_linux.py"
elif [ "$(uname -s)" = "Darwin" ]; then
    entry="$app_dir/macos/campus_macos.py"
    if [ "$#" -eq 0 ]; then
        sh "$app_dir/macos/build_app.sh"
        exec open "$app_dir/dist/SZU 校园网保活.app"
    fi
else
    entry="$app_dir/linux/campus_linux.py"
fi
if [ "$#" -eq 0 ]; then
    set -- install --desktop --open
fi
exec "${CAMPUS_PYTHON:-python3}" "$entry" "$@"
