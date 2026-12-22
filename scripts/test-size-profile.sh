#!/bin/sh
# shellcheck shell=busybox
set -eu
project=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
# shellcheck source=/dev/null
. "$project/aports/apps/size-profile.sh"
for target in x86_64 aarch64 powerpc64le riscv64; do
	(
		export CARGO_PROFILE_RELEASE_OPT_LEVEL=3 CARGO_PROFILE_RELEASE_LTO=false
		export CFLAGS=-O2 CXXFLAGS=-O3 LDFLAGS=-Wl,--as-needed
		size_profile "$target-alpine-linux-musl"
		test "$CARGO_PROFILE_RELEASE_OPT_LEVEL" = s
		test "$CARGO_PROFILE_RELEASE_LTO" = thin
		test "$CFLAGS" = "-O2 -Os -flto=thin"
		test "$CXXFLAGS" = "-O3 -Os -flto=thin"
		case "$target" in
			powerpc64le|riscv64) test "$CARGO_PROFILE_RELEASE_CODEGEN_UNITS" = 128 ;;
			*) test "$CARGO_PROFILE_RELEASE_CODEGEN_UNITS" = 16 ;;
		esac
	)
done
