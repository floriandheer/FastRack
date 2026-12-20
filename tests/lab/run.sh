#!/bin/bash
# Ubuntu Noble x86_64. Download distro dependencies separately. No app runs outside jail.
set -euo pipefail
export PATH=/usr/bin:/bin
[[ $# == 0 ]]
if [[ ! -v LAB_STAGE ]]; then
    deps=$(mktemp -d)
    trap 'rm -f -- "$deps"/*.deb; rmdir "$deps"' EXIT
    (cd "$deps"; apt-get download python3-yaml python3-requests=2.31.0+dfsg-1ubuntu1 python3-urllib3=2.0.7-1 python3-idna=3.6-2 python3-chardet python3-certifi tk8.6-blt2.5 blt python3-tk xvfb=2:21.1.12-1ubuntu1 xserver-common=2:21.1.12-1ubuntu1 libtcl8.6 libxft2 libxss1 libtk8.6 libfontenc1 libice6 libsm6 libxt6t64 libxmu6 libxpm4 libxaw7 libxfont2 libxkbfile1 x11-xkb-utils)
    env -i PATH="$PATH" LAB_STAGE="$deps" unshare -Urnimpf --mount-proc bash "$0"
    exit
fi
[[ $(id -u) == 0 && $(id -ru) == 0 && $$ == 1 ]]
mount --make-rprivate /
mount -t tmpfs -o size=550m,nodev,nosuid tmpfs /var/tmp
j=/var/tmp
mkdir -p "$j"/{tmp,home/demo,dev,etc,app/tests/lab,usr/bin,usr/lib,usr/share,var/lib/xkb,lib64}
for file in "$LAB_STAGE"/*.deb; do dpkg-deb -x "$file" "$j"; done
ln -s usr/lib "$j/lib"
ln -s usr/bin "$j/bin"
cp -a --no-preserve=ownership /usr/lib/python3.12/. "$j/usr/lib/python3.12/"
cp -a --no-preserve=ownership /usr/share/{X11,fonts,fontconfig} "$j/usr/share/"
cp -a --no-preserve=ownership /etc/fonts "$j/etc/"
cp -L /usr/bin/{python3,sh,setpriv} "$j/usr/bin/"
cp -L /lib64/ld-linux-x86-64.so.2 "$j/lib64/"
cp -r "$j/usr/lib/python3/dist-packages/." "$j/usr/lib/python3.12/"
lib="$j/usr/lib/x86_64-linux-gnu"
export LD_LIBRARY_PATH="$lib"
ldd "$j"/usr/bin/{python3,sh,setpriv,Xvfb,xkbcomp} "$j"/usr/lib/python3.12/lib-dynload/*.so > "$j/depends"
awk '$3 ~ /^\/(usr\/)?lib/ {print $3}' "$j/depends" | sort -u | xargs -r cp -L -t "$lib"
unset LD_LIBRARY_PATH
touch "$j/dev/null"
mount --bind /dev/null "$j/dev/null"
# Only versioned code and UI resources, never settings, state, profiles or snapshots.
git -c safe.directory="$PWD" ls-files -z -- '*.py' 'assets/*.png' 'assets/*.ico' 'modules/*.json' 'templates/*.txt' | tar --null -T - -cf - | tar --no-same-owner -C "$j/app" -xf -
cp modules/contact_roles.py modules/ui_contact_roles.py "$j/app/modules/"
cp tests/phase0.py "$j/app/tests/"
cp tests/lab/*.py "$j/app/tests/lab/"
exec env -i PATH=/usr/bin:/bin HOME=/home/demo USER=demo DISPLAY=:91 LANG=C.UTF-8 \
    /usr/sbin/chroot "$j" /usr/bin/setpriv --no-new-privs --bounding-set=-all --inh-caps=-all --ambient-caps=-all sh -ec '
    cd /app
    Xvfb :91 -nolisten tcp -screen 0 1600x1000x24 &
    python3 -ISB tests/phase0.py
    python3 -ISB tests/lab/check.py
    '
