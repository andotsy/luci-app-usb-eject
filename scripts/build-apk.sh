#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu

if [ "$#" -ne 2 ] || [ "$(id -u)" -ne 0 ]; then
    echo "Usage: run as root or under fakeroot: $0 /path/to/sdk/staging_dir/host/bin/apk output-directory" >&2
    exit 2
fi

apk=$(realpath "$1")
mkdir -p "$2"
output=$(realpath "$2")
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
package=luci-app-usb-eject
source="$repo/$package"
version=$(awk -F ':=' '$1 == "PKG_VERSION" { print $2 }' "$source/Makefile")
revision=$(awk -F ':=' '$1 == "PKG_RELEASE" { print $2 }' "$source/Makefile")
depends=$(awk -F ':=' '$1 == "LUCI_DEPENDS" { gsub(/\+/, "", $2); print $2 }' "$source/Makefile")
epoch=${SOURCE_DATE_EPOCH:-$(git -C "$repo" log -1 --format=%ct)}
export SOURCE_DATE_EPOCH="$epoch"

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
files="$stage/files"
mkdir -p "$files/www"
cp -a "$source/root/." "$files/"
cp -a "$source/htdocs/." "$files/www/"
mkdir -p "$files/lib/apk/packages"
LC_ALL=C find "$files" -type f -printf '/%P\n' | LC_ALL=C sort > "$stage/file-list"
mv "$stage/file-list" "$files/lib/apk/packages/$package.list"
find "$files" -type d -exec chmod 755 {} +
find "$files" -type f -exec chmod 644 {} +
chmod 755 "$files/usr/libexec/rpcd/usb-eject"
chown -R 0:0 "$files"
find "$files" -exec touch -d "@$epoch" {} +
cat > "$stage/post-install" <<'EOF'
#!/bin/sh
[ -z "$IPKG_INSTROOT" ] || exit 0
rm -f /tmp/luci-indexcache.*.json
/etc/init.d/rpcd reload 2>/dev/null || :
EOF

filename="$package-$version-r$revision.apk"
"$apk" mkpkg \
    --info "name:$package" --info "version:$version-r$revision" --info arch:noarch \
    --info license:MIT --info maintainer:andotsy \
    --info "description:Safely remove USB disks and restore their Docker containers and Samba shares." \
    --info "url:https://github.com/andotsy/luci-app-usb-eject" \
    --info "depends:$depends" --info "build-time:$epoch" \
    --script "post-install:$stage/post-install" --script "post-upgrade:$stage/post-install" \
    --files "$files" --output "$output/$filename"
(cd "$output" && sha256sum "./$filename" > SHA256SUMS)
