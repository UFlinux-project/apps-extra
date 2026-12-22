#!/bin/sh
# shellcheck shell=busybox
set -eu
export WAYLAND_DISPLAY=wayland-smoke XDG_SESSION_TYPE=wayland LIBGL_ALWAYS_SOFTWARE=1 WGPU_BACKEND=gl
printf 'pcm.!default { type null }\n' >"$HOME/asound.conf"
export ALSA_CONFIG_PATH="$HOME/asound.conf"
ulimit -c 0
weston --backend=headless-backend.so --shell=kiosk-shell.so --socket="$WAYLAND_DISPLAY" --width=1280 --height=800 \
	--idle-time=0 --log="$HOME/weston.log" &
compositor=$!
window=
# shellcheck disable=SC2329
cleanup() {
	[ -z "$window" ] || kill "$window" 2>/dev/null || true
	kill "$compositor" 2>/dev/null || true
	wait
}
trap 'cleanup' EXIT
for _attempt in $(seq 1 50); do
	[ ! -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ] || break
	sleep 0.2
done
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" || { cat "$HOME/weston.log"; exit 1; }
WAYLAND_DEBUG=client dbus-run-session -- "/usr/bin/$1" >"$HOME/app.log" 2>&1 &
window=$!
for _attempt in $(seq 1 360); do
	kill -0 "$window" 2>/dev/null || break
	if grep -Eq 'xdg_toplevel[#@][0-9]+\.configure' "$HOME/app.log" &&
		grep -Eq 'wl_surface[#@][0-9]+\.attach\(wl_buffer[#@]' "$HOME/app.log"; then
		exit 0
	fi
	sleep 0.25
done
cat "$HOME/app.log" >&2
exit 1
