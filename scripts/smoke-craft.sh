#!/bin/sh
set -eu
package=${1:?package required}
output=/home/builder/packages/apps/$(apk --print-arch)
recipe="/project/aports/apps/$package/APKBUILD"
app_id=$(sed -n 's/^_craft_app_id="\([^"]*\)"/\1/p' "$recipe")
main=$(sed -n 's/^_craft_main="\([^"]*\)"/\1/p' "$recipe")
bins=$(sed -n 's/^_craft_bins="\([^"]*\)"/\1/p' "$recipe")
# A mirror DNS failure can occur after apk has installed some dependencies.
# Retry the same transaction so the built APK still has to install and launch.
for attempt in 1 2 3; do
	if apk add --virtual .craft-smoke "$output/$package"-[0-9]*.apk \
		weston weston-backend-headless weston-shell-kiosk mesa-dri-gallium mesa-vulkan-swrast dbus; then
		break
	fi
	test "$attempt" -lt 3 || exit 1
	sleep "$((attempt * 5))"
done
smoke=$(mktemp -d)
trap 'rm -rf "$smoke"; apk del .craft-smoke' EXIT
chown builder:builder "$smoke"
test -f "/usr/share/applications/$app_id.desktop"
test -f "/usr/share/metainfo/$app_id.metainfo.xml"
for bin in $bins; do
	test -x "/usr/bin/$bin"
	case "$bin" in
		notecraft-cli) timeout 120 su -s /bin/sh builder -c "HOME=$smoke /usr/bin/$bin commands" ;;
		*-cli) timeout 120 su -s /bin/sh builder -c "HOME=$smoke /usr/bin/$bin --help" ;;
	esac
done
# Test the installed UI through a headless Wayland compositor and require it
# to commit a surface. This avoids mistaking a stuck process for a working UI.
su -s /bin/sh builder -c "HOME=$smoke XDG_RUNTIME_DIR=$smoke sh /project/scripts/smoke-craft-ui.sh $main"
