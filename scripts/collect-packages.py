#!/usr/bin/env python3
"""Verify the complete release matrix before sending packages to the signing job."""
import argparse
import json
from pathlib import Path
import re
import shutil

from apk3 import metadata

ROOT = Path(__file__).resolve().parents[1]
ARCHES = json.loads((ROOT / "config/architectures.json").read_text())


def collect(spool, out, packages):
    recipes = {p.parent.name: p for p in (ROOT / "aports/apps").glob("*/APKBUILD")}
    if not packages or len(set(packages)) != len(packages) or set(packages) - recipes.keys():
        raise ValueError("Invalid release package selection")
    version = {}
    for package in packages:
        text = recipes[package].read_text()
        pkgver = re.search(r"^pkgver=([a-z0-9._]+)$", text, re.M)[1]
        pkgrel = re.search(r"^pkgrel=([0-9]+)$", text, re.M)[1]
        version[package] = f"{pkgver}-r{pkgrel}"

    expected = {f"apk-{arch}-{package}" for arch in ARCHES for package in packages}
    found = {path.name for path in spool.iterdir()}
    if found != expected:
        raise ValueError(f"Unexpected shards {sorted(found - expected)}, missing shards {sorted(expected - found)}")
    layouts = {}
    for arch in ARCHES:
        files = set()
        for package in packages:
            folder = spool / f"apk-{arch}-{package}"
            specific = {}
            for apk in sorted(folder.glob("*.apk")):
                info = metadata(apk)
                name = info["name"]
                if (info["origin"] != package or info["version"] != version[package]
                        or info["arch"] not in (arch, "noarch") or name in specific
                        or (name != package and not name.startswith(package + "-"))
                        or apk.name != f'{name}-{info["version"]}.apk'
                        or apk.name in files):
                    raise ValueError(f"Unexpected metadata or collision in {apk}")
                if not apk.with_suffix(".pub").is_file():
                    raise ValueError(f"Missing build signature key for {apk}")
                specific[name] = info["arch"]
                files.add(apk.name)
            if specific.get(package) != arch:
                raise ValueError(f"{arch} missing native {package}")
            if package == "horizonmc" and specific != {"horizonmc": arch, "horizonmc-client": arch}:
                raise ValueError(f"{arch} missing matching HorizonMC client")
            if set(specific) != layouts.setdefault(package, set(specific)):
                raise ValueError(f"{arch} has different {package} subpackages")
    for arch in ARCHES:
        dest = out / arch
        dest.mkdir(parents=True)
        for package in packages:
            folder = spool / f"apk-{arch}-{package}"
            for apk in folder.glob("*.apk"):
                shutil.copyfile(apk, dest / apk.name)
                key = apk.with_suffix(".pub")
                shutil.copyfile(key, dest / key.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", required=True, help="Comma-separated recipes selected by the matrix")
    parser.add_argument("--spool", type=Path, default=ROOT / ".spool")
    parser.add_argument("--out", type=Path, default=ROOT / "out/packages")
    args = parser.parse_args()
    collect(args.spool, args.out, args.packages.split(","))
