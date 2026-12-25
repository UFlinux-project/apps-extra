# shellcheck shell=sh
# Shared build/staging logic for every Craft app in this repository.
#
# Shared Cargo and APK staging used by the Craft recipes.
# shellcheck source=/dev/null
. "$startdir/../size-profile.sh"

_craft_target=${CRAFT_CROSS_TARGET:-$CTARGET}
_craft_upstream=${_craft_upstream:-packaging/linux}
_craft_hicolor=${_craft_hicolor:-assets/app-icon/hicolor}

# The nightly identity binds the version to its upstream date. Stable builds
# use SOURCE_DATE_EPOCH for reproducible binary and AppStream metadata.
_craft_release_date() {
	if [ -n "${_craft_nightly:-}" ]; then
		local nightly_date
		nightly_date=$(printf '%s\n' "$_craft_nightly" |
			sed -n 's/^.*-nightly\.\([0-9]\{4\}\)\([0-9]\{2\}\)\([0-9]\{2\}\)\..*$/\1-\2-\3/p')
		if [ -z "$nightly_date" ]; then
			printf 'Invalid nightly date in %s\n' "$_craft_nightly" >&2
			return 1
		fi
		printf '%s\n' "$nightly_date"
	else
		date -u -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y-%m-%d
	fi
}

# The version lives in exactly one place upstream: [workspace.package] in the root
# Cargo.toml. Fail loudly if our pkgver drifted from it (a mis-tagged release, or a
# lockfile that was not regenerated) rather than shipping metadata that disagrees
# with the binary.
_craft_check_version() {
	local got
	got=$(awk '
		/^\[/ { in_pkg = ($0 == "[workspace.package]" || $0 == "[package]") ; next }
		in_pkg && $1 == "version" { gsub(/[" ]/, "", $3); print $3; exit }
	' "$builddir/Cargo.toml")
	if [ "$got" != "${_craft_version:-$pkgver}" ]; then
		echo "ERROR: $_craft_app Cargo.toml says version=$got, expected ${_craft_version:-$pkgver}" >&2
		return 1
	fi
}

prepare() {
	default_prepare || return 1
	_craft_check_version
}

build() {
	_craft_build
}

_craft_require_i18n() {
	local catalog
	for catalog in "$CRAFT_I18N_DIR"/locales/*/"$_craft_app.tsv"; do
		[ ! -s "$catalog" ] || return 0
	done
	printf 'ERROR: no catalog for %s in %s/locales\n' "$_craft_app" "$CRAFT_I18N_DIR" >&2
	return 1
}

_craft_build() {
	if [ -n "${CRAFT_CROSS_INPUT:-}" ]; then
		test -x "$CRAFT_CROSS_INPUT/$CTARGET/release/$_craft_main"
		return
	fi
	size_profile "$_craft_target" "${CRAFT_CROSS_TARGET:-}" || return 1
	if [ -n "${_craft_i18n_commit:-}" ]; then
		export CRAFT_I18N_DIR="$srcdir/craft-i18n-$_craft_i18n_commit" CRAFT_I18N_REQUIRED=1
		_craft_require_i18n || return 1
	fi
	local CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$builddir/target}/$pkgname"
	export CARGO_TARGET_DIR
	export CARGO_NET_GIT_FETCH_WITH_CLI=true
	local prefix release_date
	prefix=$(printf '%s' "$_craft_app" | tr '[:lower:]-' '[:upper:]_')
	release_date=$(_craft_release_date) || return 1
	export "${prefix}_BUILD_SHA=$_commit" "${prefix}_BUILD_DATE=$release_date"
	if [ -n "${_craft_nightly:-}" ]; then
		export "${prefix}_BUILD_CHANNEL=nightly-v1" "${prefix}_VERSION=$_craft_nightly"
	fi

	set -- --release --locked --target "$_craft_target"
	if [ -n "${_craft_features:-}" ]; then
		set -- "$@" --features "$_craft_features"
	fi
	local crate
	for crate in $_craft_crates; do
		set -- "$@" -p "$crate"
	done
	cargo build "$@" --bins || return 1

	if [ "${_craft_man:-}" = yes ]; then
		set -- --release --locked --target "$_craft_target" -p "$_craft_app-cli"
		if [ -n "${_craft_doc_features:-}" ]; then
			set -- "$@" --features "$_craft_doc_features"
		fi
		cargo build "$@" --example man-and-completions || return 1
	fi
}

package() {
	_craft_package
}

_craft_package() {
	local bin
	# Respect an out-of-tree CARGO_TARGET_DIR: the CI driver points it at a
	# bind-mounted cache so incremental rebuilds survive between runs.
	local bindir="${CRAFT_CROSS_INPUT:-${CARGO_TARGET_DIR:-$builddir/target}/$pkgname}/$CTARGET/release"

	for bin in $_craft_bins; do
		install -Dm755 "$bindir/$bin" "$pkgdir/usr/bin/$bin" || return 1
	done

	# Desktop entry, MIME package and AppStream metadata all come straight from
	# upstream, so translations, keywords and icon names stay in sync with the
	# upstream Flatpak/deb packages.
	install -Dm644 "$_craft_upstream/$_craft_app_id.desktop" \
		"$pkgdir/usr/share/applications/$_craft_app_id.desktop" || return 1
	if [ -n "${_craft_extra_desktop:-}" ]; then
		install -Dm644 "$_craft_upstream/$_craft_extra_desktop" \
			"$pkgdir/usr/share/applications/$_craft_extra_desktop" || return 1
	fi
	if [ -f "$_craft_upstream/$_craft_app_id.mime.xml" ]; then
		install -Dm644 "$_craft_upstream/$_craft_app_id.mime.xml" \
			"$pkgdir/usr/share/mime/packages/$_craft_app_id.xml" || return 1
	fi
	if [ -f "$_craft_upstream/$_craft_app_id.thumbnailer" ]; then
		install -Dm644 "$_craft_upstream/$_craft_app_id.thumbnailer" \
			"$pkgdir/usr/share/thumbnailers/$_craft_app_id.thumbnailer" || return 1
	fi
	local metainfo="$pkgdir/usr/share/metainfo/$_craft_app_id.metainfo.xml"
	mkdir -p "$pkgdir/usr/share/metainfo" || return 1
	if [ -f "$_craft_upstream/$_craft_app_id.metainfo.xml.in" ]; then
		local release_date
		release_date=$(_craft_release_date) || return 1
		sed -e "s/@VERSION@/${_craft_nightly:-$pkgver}/g" -e "s/@DATE@/$release_date/g" \
			"$_craft_upstream/$_craft_app_id.metainfo.xml.in" >"$metainfo" || return 1
	else
		install -Dm644 "$_craft_upstream/$_craft_app_id.metainfo.xml" "$metainfo" || return 1
	fi

	mkdir -p "$pkgdir/usr/share/icons/hicolor" || return 1
	local icon size
	if [ -n "${_craft_flat_icons:-}" ]; then
		for size in 32 64 128 256 512; do
			install -Dm644 "$_craft_flat_icons/$_craft_app-$size.png" \
				"$pkgdir/usr/share/icons/hicolor/${size}x$size/apps/$_craft_app_id.png" || return 1
		done
	else
		for icon in "$_craft_hicolor"/*/apps/"$_craft_app_id".*; do
			[ -f "$icon" ] || continue
			install -Dm644 "$icon" "$pkgdir/usr/share/icons/hicolor/${icon#"$_craft_hicolor"/}" || return 1
		done
	fi
	test -n "$(find "$pkgdir/usr/share/icons" -type f -print -quit)" || return 1

	mkdir -p "$pkgdir/usr/share/doc/$_craft_app"
	local doc
	for doc in README.md LICENSE LICENSE-MIT LICENSE-APACHE LICENSE-BRAND ATTRIBUTION.md COPYRIGHT NOTICE; do
		[ -f "$doc" ] && cp "$doc" "$pkgdir/usr/share/doc/$_craft_app/"
	done
	if [ -n "${_craft_i18n_commit:-}" ]; then
		local translations="$srcdir/craft-i18n-$_craft_i18n_commit"
		local notice_dir="$pkgdir/usr/share/doc/$_craft_app/craft-i18n"
		install -d "$notice_dir" || return 1
		cp "$translations"/LICENSE-MIT "$translations"/LICENSE-APACHE \
			"$translations"/ATTRIBUTION.md "$notice_dir/" || return 1
		if [ -d "$translations/language-data/licences" ]; then
			cp -R "$translations/language-data/licences" "$notice_dir/language-data-licences" || return 1
		fi
	fi

	if [ "${_craft_man:-}" = yes ]; then
		# The example is a program, not a directory: it takes one argument, an
		# output directory, and writes the man pages and completions into it.
		# Upstream's own packaging.sh runs it the same way. $tmpdir is created
		# by default_prepare() and skipped by abuild's stray-file check.
		local gen="$bindir/examples/man-and-completions" out="$tmpdir/man"
		[ -x "$gen" ] || {
			echo "ERROR: $_craft_app-cli's man-and-completions example is" \
				"missing; the -doc and -completion subpackages have no input" >&2
			return 1
		}
		mkdir -p "$out"
		"$gen" "$out" || return 1
		install -Dm644 -t "$pkgdir/usr/share/man/man1" "$out"/*.1
		# The completion files are named the way Alpine's completion subpackages
		# expect: the command name, no suffix for bash, an underscore prefix for
		# zsh. clap_complete also writes elvish and PowerShell, which have no
		# home in an Alpine package.
		install -Dm644 "$out/$_craft_app-cli.bash" \
			"$pkgdir/usr/share/bash-completion/completions/$_craft_app-cli"
		install -Dm644 "$out/_$_craft_app-cli" \
			"$pkgdir/usr/share/zsh/site-functions/_$_craft_app-cli"
		install -Dm644 "$out/$_craft_app-cli.fish" \
			"$pkgdir/usr/share/fish/vendor_completions.d/$_craft_app-cli.fish"
	fi

	# Same validators upstream CI uses: a broken desktop entry or metainfo file
	# fails the build here rather than in the user's application menu.
	if command -v desktop-file-validate >/dev/null; then
		desktop-file-validate "$pkgdir/usr/share/applications/$_craft_app_id.desktop" || return 1
	fi
	if command -v appstreamcli >/dev/null; then
		appstreamcli validate --no-net --explain \
			"$metainfo" || return 1
	fi
}
