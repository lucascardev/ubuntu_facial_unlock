#!/bin/bash
set -euo pipefail
umask 022
[[ $(dpkg --print-architecture) == amd64 ]]
revision=$(git rev-parse --verify HEAD)
version="1.0+git$(git show -s --format=%ct HEAD).g${revision:0:8}"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
make install DESTDIR="$stage"
printf '%s\n' "$revision" > "$stage/usr/lib/facial-unlock/revision"
install -D -m755 packaging/maintenance "$stage/usr/lib/facial-unlock/maintenance"
install -d "$stage/DEBIAN"
install -m755 packaging/postinst packaging/prerm "$stage/DEBIAN/"
sed "s/@VERSION@/$version/" packaging/control > "$stage/DEBIAN/control"
chmod 755 "$stage"
dpkg-deb --root-owner-group --build "$stage" build/facial-unlock_amd64.deb
