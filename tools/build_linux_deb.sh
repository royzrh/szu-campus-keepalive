#!/bin/sh
# Build dist/szu-campus-keepalive-<version>-linux.deb (Debian / Ubuntu) from the Linux package files.
# Installs to /opt/szu-campus-keepalive with a "szu-campus-keepalive" command and a menu entry.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
version=$(sed -n "s/^__version__ = '\(.*\)'/\1/p" "$root/common/campus_core.py")
[ -n "$version" ] || { echo 'Version number not found.' >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

python3 -B "$root/tools/build_linux_package.py" --output "$work/tar" >/dev/null
pkg="$work/pkg"
mkdir -p "$pkg/opt/szu-campus-keepalive" "$pkg/usr/bin" "$pkg/usr/share/applications" "$pkg/DEBIAN"
tar -xzf "$work/tar/szu-campus-keepalive-$version-linux.tar.gz" -C "$pkg/opt/szu-campus-keepalive"

cat > "$pkg/usr/bin/szu-campus-keepalive" <<'EOF'
#!/bin/sh
# Dependencies come from apt, so use the system Python, not one earlier on PATH.
CAMPUS_PYTHON="${CAMPUS_PYTHON:-/usr/bin/python3}" exec sh /opt/szu-campus-keepalive/start.sh "$@"
EOF
chmod 755 "$pkg/usr/bin/szu-campus-keepalive"

# First launch installs the per-user service and opens the panel (start.sh with no arguments).
cat > "$pkg/usr/share/applications/szu-campus-keepalive.desktop" <<'EOF'
[Desktop Entry]
Version=1.0
Type=Application
Name=SZU 校园网保活
Name[en]=SZU Campus Keepalive
Comment=深圳大学校园网自动登录与保活
Exec=szu-campus-keepalive
Icon=network-wireless
Terminal=false
Categories=Network;Utility;
Keywords=SZU;校园网;保活;
EOF

cat > "$pkg/DEBIAN/control" <<EOF
Package: szu-campus-keepalive
Version: $version
Section: net
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-cryptography, python3-pexpect, xdg-utils
Maintainer: royzrh <royzrh@users.noreply.github.com>
Homepage: https://github.com/royzrh/szu-campus-keepalive
Description: SZU campus network keepalive
 Automatic login and keepalive for the Shenzhen University campus network,
 dormitory (Dr.COM) and teaching areas, with a local management panel.
EOF

find "$pkg" -type d -exec chmod 755 {} +
mkdir -p "$root/dist"
dpkg-deb --root-owner-group --build "$pkg" "$root/dist/szu-campus-keepalive-$version-linux.deb" >/dev/null
echo "$root/dist/szu-campus-keepalive-$version-linux.deb"
