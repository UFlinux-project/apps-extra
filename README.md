# UFLinux Apps Extra

Secondary applications for UFLinux. This repository maintains 23 apps from
the ArtCraft Launcher catalog and the HorizonMC launcher and client. Packages
are built from source for `x86_64`, `aarch64`, `ppc64le` and `riscv64`.
The release profile uses Cargo `opt-level=s` and ThinLTO, with Clang
`-Os -flto=thin` for bundled C and C++. Rust uses 4 codegen units on `x86_64`
and `aarch64` and 16 on `ppc64le` and `riscv64`. SolidCraft also uses 16 on
`aarch64`.

## Install

Use the signed UFLinux APK repository alongside Alpine 3.25 main and community.

```text
v3 https://repo.uflinux.org/apk/v3.25/uflinux
```

For example, install `photocraft` or `horizonmc` with `doas apk add`. The latter
pulls in the matching `horizonmc-client` package automatically. The APK signing
key and setup steps are covered in the
[UFLinux APK v3 guide](https://github.com/UFlinux-project/uflinux/blob/main/docs/apkv3.md).

BoxCraft ships the manager, CLI, and server on all four architectures.
The pinned upstream Linux backend can start virtual machines on `x86_64`
with KVM. The other Linux builds provide the management tools.

## Build

Each recipe under `aports/apps` pins an upstream commit and archive SHA-512.
BoxCraft uses a pinned source snapshot until upstream tags a release.
StencilCraft and LoopCraft use pinned nightly source because upstream has yet
to tag stable releases. The shared helper installs upstream desktop entries,
icons, licenses, and the binaries listed by the recipe. Apps that read shared
Craft translations embed the catalogs from a checksum-pinned `craft-i18n`
archive. The app controls which languages it offers and falls back to English
for untranslated strings.
For a new recipe, add its origin to the shared publisher's Apps Extra
allowlist before publishing it.

```sh
sudo scripts/build.sh --arch x86_64 --package photocraft --stage packages
sudo scripts/build.sh --stage index

wasm=$(mktemp -d)/horizon-wasm-std.wasm
sh scripts/horizon-wasm.sh "$wasm"
sudo scripts/build.sh --arch x86_64 --package horizonmc --stage packages --horizon-wasm "$wasm"
```

Local builds write APKs and their disposable signing keys to
`out/packages/<arch>/`. The index stage writes the test repository to
`out/repository/`. For a target different from the host, enable the kernel's
QEMU binfmt handler with the `F` flag. For ppc64le and riscv64, a native Alpine
host chroot compiles against the target musl sysroot and the target chroot
packages and tests the result.

## Release

Dispatch **Build and publish apps-extra** on `main`. Leave `packages` empty to
build the full catalog. Give a comma-separated list to rebuild selected recipes.
Each selected recipe must build and pass installation checks on all four
architectures before signing. Keep `publish` off for validation runs.

The first publication needs the full catalog. The origin switches HorizonMC
ownership and publishes the new launcher and client in the same snapshot. Set
`APPS_EXTRA_UPDATES_ENABLED=true` after that first publication to enable
daily source updates for the Craft apps and HorizonMC. The workflow commits
verified pins and dispatches builds of the changed packages on all four
architectures. The existing feed is updated when the selected builds all pass.
See the [publisher setup and cutover](https://github.com/UFlinux-project/uflinux/blob/main/docs/github-setup.md).

The updater tracks stable upstream releases. BoxCraft, LoopCraft and StencilCraft
keep their pinned preview until a stable release reaches the pinned version.
A source archive that fails validation or breaks a downstream patch needs
manual attention. Its existing pin is kept while other apps can update.

Use the workflow's **dry run** input to preview available updates, or run the
Craft updater locally.

```sh
python3 scripts/update-craft-apps.py --dry-run
python3 scripts/update-craft-apps.py --app photocraft
```
