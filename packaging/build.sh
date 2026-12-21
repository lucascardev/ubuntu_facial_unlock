#!/bin/bash
set -euo pipefail
umask 022
[[ $(dpkg --print-architecture) == amd64 ]]
revision=$(git rev-parse --verify HEAD)
version="1.1.1+git$(git show -s --format=%ct HEAD).g${revision:0:8}"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
make install DESTDIR="$stage"
/usr/bin/python3 -I packaging/bundle.py "$stage"
printf '%s\n' "$revision" > "$stage/usr/lib/facial-unlock/revision"
install -D -m755 packaging/maintenance "$stage/usr/lib/facial-unlock/maintenance"
install -m755 packaging/setup-camera "$stage/usr/lib/facial-unlock/setup-camera"
install -d "$stage/DEBIAN"
install -m755 packaging/postinst packaging/prerm "$stage/DEBIAN/"
sed "s/@VERSION@/$version/" packaging/control > "$stage/DEBIAN/control"
chmod 755 "$stage"
/usr/bin/python3 -IB packaging/check-bundle.py "$stage"
dpkg-deb --root-owner-group --build "$stage" build/facial-unlock_amd64.deb
