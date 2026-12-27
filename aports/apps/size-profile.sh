# shellcheck shell=sh
# abuild and upstream workspaces can supply their own release defaults.
size_profile() {
	local target="$1" cross="${2:-}"
	local native_flags="-Os -flto=thin"
	export PATH="/usr/lib/llvm23/bin:$PATH"
	export CARGO_INCREMENTAL=0 CARGO_PROFILE_RELEASE_OPT_LEVEL=s CARGO_PROFILE_RELEASE_LTO=thin
	case "${pkgname:-}:$target" in
		solidcraft:aarch64-*|solidcraft:x86_64-*)
			# The native ThinLTO link can exceed the CI step limit.
			export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
			export CARGO_PROFILE_RELEASE_DEBUG=0 ;;
		*:powerpc64le-*|*:riscv64-*) export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16 ;;
		*) export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=4 ;;
	esac
	unset CARGO_ENCODED_RUSTFLAGS
	export RUSTFLAGS="-C target-feature=-crt-static -C linker=clang -C link-arg=-fuse-ld=lld -C link-arg=-Os"
	if [ -n "$cross" ]; then
		local sysroot=/target-sysroot
		test -d "$sysroot/usr/lib/rustlib/$target/lib" || return 1
		export RUSTFLAGS="$RUSTFLAGS --sysroot=$sysroot/usr -C link-arg=--target=$target -C link-arg=--sysroot=$sysroot"
		# cc-rs and pkg-config use these only for the target. Build scripts
		# and proc macros still link against their host's native libraries.
		unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS PKG_CONFIG_PATH
		export TARGET_CC="clang --target=$target --sysroot=$sysroot"
		export TARGET_CXX="clang++ --target=$target --sysroot=$sysroot"
		export TARGET_AR=llvm-ar TARGET_CFLAGS="$native_flags" TARGET_CXXFLAGS="$native_flags"
		export TARGET_LDFLAGS="-fuse-ld=lld $native_flags"
		export TARGET_PKG_CONFIG_SYSROOT_DIR="$sysroot"
		export TARGET_PKG_CONFIG_LIBDIR="$sysroot/usr/lib/pkgconfig:$sysroot/usr/share/pkgconfig"
		export TARGET_PKG_CONFIG_ALLOW_CROSS=1
		export BINDGEN_EXTRA_CLANG_ARGS="--target=$target --sysroot=$sysroot"
	else
		# Cargo's RUSTFLAGS apply to target crates with --target. Host build
		# scripts can also link archives containing Clang ThinLTO objects.
		local cargo_target
		cargo_target=$(printf '%s' "$target" | tr '[:lower:]-' '[:upper:]_')
		export "CARGO_TARGET_${cargo_target}_LINKER=$startdir/../clang-lld.sh"
		export CC=clang CXX=clang++ AR=llvm-ar
		export CFLAGS="${CFLAGS:-} $native_flags" CXXFLAGS="${CXXFLAGS:-} $native_flags"
		export LDFLAGS="${LDFLAGS:-} -fuse-ld=lld $native_flags"
	fi
	printf '%s: Cargo opt-level=%s, LTO=%s, codegen-units=%s, C/C++ %s\n' \
		"$target" "$CARGO_PROFILE_RELEASE_OPT_LEVEL" "$CARGO_PROFILE_RELEASE_LTO" \
		"$CARGO_PROFILE_RELEASE_CODEGEN_UNITS" "$native_flags"
}
