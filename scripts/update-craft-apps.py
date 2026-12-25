#!/usr/bin/env python3
"""Refresh the sources of the Craft apps from their latest stable GitHub releases."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request

from source_pins import COMMIT, check_patches, replace_recipe, tagged_commit

RECIPES = Path(__file__).resolve().parents[1] / "aports/apps"
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
REPO = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
NIGHTLY = rf"v({VERSION})-nightly\.[0-9]{{8}}\.[0-9]+\.[0-9]+\.g[0-9a-f]{{12}}"
I18N_SOURCE = ('craft-i18n-$_craft_i18n_commit.tar.gz::'
               'https://codeload.github.com/storytold/craft-i18n/tar.gz/$_craft_i18n_commit')


def request(url, token=None):
    req = urllib.request.Request(url, headers={"User-Agent": "uflinux-apps-extra"})
    if token:
        req.add_unredirected_header("Authorization", "Bearer " + token)
    return urllib.request.urlopen(req, timeout=120)


def latest_version(repo, prerelease):
    try:
        with request(f"https://api.github.com/repos/{repo}/releases/latest",
                     os.environ.get("GITHUB_TOKEN")) as response:
            release = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404 and prerelease:
            return None
        raise
    tag = release["tag_name"]
    match = re.fullmatch(rf"v({VERSION})", tag) if isinstance(tag, str) else None
    if not match or release["draft"] or release["prerelease"]:
        raise ValueError(f"unexpected stable release tag {release['tag_name']!r}")
    return match[1]


def validate_archive(recipe, repo, commit, version):
    url = f"https://codeload.github.com/{repo}/tar.gz/{commit}"
    root = f"{repo.split('/')[1]}-{commit}"
    with tempfile.TemporaryFile() as archive_file:
        with request(url) as response:
            shutil.copyfileobj(response, archive_file)
        archive_file.seek(0)
        checksum = hashlib.file_digest(archive_file, "sha512").hexdigest()
        archive_file.seek(0)
        with tarfile.open(fileobj=archive_file, mode="r:gz") as archive:
            member = archive.getmember(f"{root}/Cargo.toml")
            if not member.isfile():
                raise ValueError("Cargo.toml is not a regular file")
            with archive.extractfile(member) as manifest:
                data = tomllib.loads(manifest.read().decode())
            package = data.get("workspace", {}).get("package", data.get("package", {}))
            if package.get("version") != version:
                raise ValueError(f"tag v{version} disagrees with Cargo.toml version {package.get('version')!r}")
            if not archive.getmember(f"{root}/Cargo.lock").isfile():
                raise ValueError("Cargo.lock is not a regular file")
            check_patches(archive, root, recipe)
            try:
                pin = archive.getmember(f"{root}/craft-i18n.rev")
            except KeyError:
                return checksum, None
            if not pin.isfile() or pin.size > 256:
                raise ValueError("invalid craft-i18n.rev")
            with archive.extractfile(pin) as contents:
                revision = contents.read().decode().strip()
            if not re.fullmatch(COMMIT, revision):
                raise ValueError("invalid craft-i18n.rev commit")
    return checksum, revision


def locale_checksum(name, revision):
    url = f"https://codeload.github.com/storytold/craft-i18n/tar.gz/{revision}"
    with tempfile.TemporaryFile() as archive_file:
        with request(url) as response:
            shutil.copyfileobj(response, archive_file)
        archive_file.seek(0)
        digest = hashlib.file_digest(archive_file, "sha512").hexdigest()
        archive_file.seek(0)
        expected = re.compile(rf"craft-i18n-{revision}/locales/[^/]+/{re.escape(name)}\.tsv")
        with tarfile.open(fileobj=archive_file, mode="r:gz") as archive:
            if not any(member.isfile() and member.size and expected.fullmatch(member.name)
                       for member in archive):
                raise ValueError(f"craft-i18n {revision} has no catalog for {name}")
    return digest


def update_locales(text, name, revision, archive_sum):
    pin = re.search(rf"^_craft_i18n_commit=({COMMIT})$", text, re.M)
    if revision is None or (pin and revision == pin[1]):
        return text
    checksum = locale_checksum(name, revision)
    new_sum = f"{checksum}  craft-i18n-{revision}.tar.gz"
    pin_line = f"_craft_i18n_commit={revision}"
    if pin:
        old_sum = re.search(rf"^[0-9a-f]{{128}}  craft-i18n-{pin[1]}\.tar\.gz$", text, re.M)
        if not old_sum:
            raise ValueError("missing craft-i18n archive checksum")
        return text.replace(pin[0], pin_line, 1).replace(old_sum[0], new_sum, 1)

    source = re.search(r'^source="[^"\n]+', text, re.M)
    commit = re.search(rf"^_commit={COMMIT}$", text, re.M)
    if not source or not commit:
        raise ValueError("cannot add craft-i18n to recipe source list")
    return (text.replace(commit[0], commit[0] + "\n" + pin_line, 1)
            .replace(source[0], source[0] + "\n\t" + I18N_SOURCE, 1)
            .replace(archive_sum, archive_sum + "\n" + new_sum, 1))


def field(text, name, pattern):
    match = re.search(rf"^{name}=({pattern})$", text, re.M)
    if not match:
        raise ValueError(f"invalid or missing {name}")
    return match[1]


def update(recipe, dry_run):
    text = recipe.read_text()
    name = field(text, "pkgname", re.escape(recipe.parent.name))
    url = field(text, "url", rf'"https://github\.com/{REPO}"')
    repo = url.strip('"').removeprefix("https://github.com/")
    tag = field(text, "_tag", rf"(?:v{VERSION}|{NIGHTLY}|snapshot)")
    nightly = re.fullmatch(NIGHTLY, tag)
    prerelease = nightly is not None or tag == "snapshot"
    old_version = field(text, "_craft_version", VERSION) if prerelease else tag[1:]
    pkgver = field(text, "pkgver", re.escape(old_version) + (r"_pre[0-9]+" if prerelease else ""))
    revision = field(text, "pkgrel", r"[0-9]+")
    old_commit = field(text, "_commit", COMMIT)
    checksum_line = re.search(rf"^[0-9a-f]{{128}}  {re.escape(name)}-{old_commit}\.tar\.gz$", text, re.M)
    if not checksum_line:
        raise ValueError("missing pinned archive checksum")
    version = latest_version(repo, prerelease)
    if version is None or tuple(map(int, version.split("."))) < tuple(map(int, old_version.split("."))):
        print(f"kept {name} {pkgver}-r{revision} (no newer stable release)")
        return
    if version == old_version and not prerelease:
        print(f"current {name} {pkgver}-r{revision}")
        return
    commit = tagged_commit(repo, f"v{version}")
    checksum, locale_revision = validate_archive(recipe, repo, commit, version)
    archive_sum = f"{checksum}  {name}-{commit}.tar.gz"
    updated = text.replace(checksum_line[0], archive_sum, 1)
    for key, value in (("pkgver", version), ("pkgrel", "0"), ("_tag", f"v{version}"), ("_commit", commit)):
        updated = re.sub(rf"^{key}=.*$", f"{key}={value}", updated, count=1, flags=re.M)
    if prerelease:
        updated = re.sub(r"^_craft_(?:version|nightly)=.*\n", "", updated, flags=re.M)
    updated = update_locales(updated, name, locale_revision, archive_sum)
    if not dry_run:
        replace_recipe(recipe, text, updated)
    print(f"updated {name} {pkgver}-r{revision} -> {version}-r0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="report changes without rewriting recipes")
    recipes = {p.parent.name: p for p in RECIPES.glob("*/APKBUILD") if p.parent.name != "horizonmc"}
    parser.add_argument("--app", action="append", choices=sorted(recipes), help="only check this app (repeatable)")
    args = parser.parse_args()
    failed = False
    for name in sorted(set(args.app or recipes)):
        try:
            update(recipes[name], args.dry_run)
        except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.SubprocessError) as error:
            print(f"failed {name}: {error}")
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
