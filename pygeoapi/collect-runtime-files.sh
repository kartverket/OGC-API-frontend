#!/bin/sh
# Installs Debian packages in a -dev stage and copies their runtime files to a staging
# directory that can be copied into a shell-less runtime image.
#
# Usage: collect-runtime-files.sh <dest> <package>...
#
# Copied:
# - all files from the requested packages and the packages apt pulled in with them
# - all shared libraries these files link against (owning packages included)
# - dpkg status entries in <dest>/var/lib/dpkg/status.d/, so scanners still see the packages
set -eu

dest=$1
shift

command -v ldd > /dev/null || { echo "ldd is required" >&2; exit 1; }

# Packages the runtime image already provides, or that must not end up in it (shells, tools).
excluded='^(apt|bash|coreutils|dash|debconf|dpkg|libc6|libc-bin|perl|perl-base|perl-modules-.*|python3|python3-minimal|python3\.13|python3\.13-minimal|libpython3\.13|libpython3\.13-minimal|libpython3\.13-stdlib|sensible-utils)$'

work=$(mktemp -d)
dpkg-query -W -f='${Package}\n' | sort > "$work/before"

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$@"
rm -rf /var/lib/apt/lists/*

dpkg-query -W -f='${Package}\n' | sort > "$work/after"
{ comm -13 "$work/before" "$work/after"; printf '%s\n' "$@"; } | sort -u > "$work/packages"

# Canonical path, so merged-/usr paths like /lib/... become /usr/lib/...
canonical() {
    printf '%s/%s\n' "$(readlink -f "$(dirname "$1")")" "$(basename "$1")"
}

package_files() {
    grep -Ev "$excluded" "$1" | xargs dpkg-query -L | while read -r f; do
        if [ -L "$f" ] || [ -f "$f" ]; then
            canonical "$f"
        fi
    done | sort -u
}

# Add the packages owning every shared library the selected files link against.
package_files "$work/packages" > "$work/files"
grep -E '\.so(\.[0-9]+)*$' "$work/files" | while read -r f; do
    ldd "$f" 2>/dev/null | awk '$2 == "=>" && $3 ~ /^\// { print $3 }'
done | sort -u > "$work/libs"

owners() {
    { dpkg-query -S "$1" 2>/dev/null || dpkg-query -S "$(canonical "$1")" 2>/dev/null || true; } |
        awk '!/^diversion by / && /: / { sub(/: .*/, ""); gsub(/,/, "\n"); print }' |
        grep -v '^$' || true
}

while read -r lib; do
    owners "$lib"
done < "$work/libs" >> "$work/packages"
sort -u -o "$work/packages" "$work/packages"

package_files "$work/packages" > "$work/files"
mkdir -p "$dest"
tar -cf - -T "$work/files" | tar -xf - -C "$dest"

# Library paths may be symlinks managed by update-alternatives (/etc/alternatives); copy the target.
while read -r lib; do
    target=$dest$(canonical "$lib")
    if [ ! -e "$target" ] && ! owners "$lib" | grep -Eq "$excluded"; then
        mkdir -p "$(dirname "$target")"
        cp -L "$lib" "$target"
    fi
done < "$work/libs"

mkdir -p "$dest/var/lib/dpkg/status.d"
grep -Ev "$excluded" "$work/packages" | while read -r p; do
    dpkg-query -s "$p" > "$dest/var/lib/dpkg/status.d/$p"
done

echo "Collected $(grep -Evc "$excluded" "$work/packages") packages:"
grep -Ev "$excluded" "$work/packages"
rm -rf "$work"
