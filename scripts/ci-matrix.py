#!/usr/bin/env python3
"""Resolve a GitHub Actions build selection against the APKBUILD inventory."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ARCHES = json.loads((ROOT / "config/architectures.json").read_text())
PACKAGES = sorted(recipe.parent.name for recipe in (ROOT / "aports/apps").glob("*/APKBUILD"))


def select(wanted):
    names = {name.strip() for name in wanted.split(",") if name.strip()}
    if unknown := names.difference(PACKAGES):
        raise SystemExit("Unknown recipes: " + ", ".join(sorted(unknown)))
    return sorted(names) if names else PACKAGES


def matrix(names):
    # SolidCraft can take several hours, so queue it first on every architecture.
    ordered = sorted(names, key=lambda package: (package != "solidcraft", package))
    return {"include": [
        {"arch": arch, "package": package, "emulated": arch not in {"x86_64", "aarch64"},
         "runner": spec["runner"]}
        for package in ordered for arch, spec in ARCHES.items()
    ]}


if __name__ == "__main__":
    names = select(os.environ.get("PACKAGES", ""))
    epoch = subprocess.check_output(["git", "show", "-s", "--format=%ct"], cwd=ROOT, text=True).strip()
    values = {"matrix": json.dumps(matrix(names)), "packages": ",".join(names), "epoch": epoch}
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") if "GITHUB_OUTPUT" in os.environ else sys.stdout as out:
        for name, value in values.items():
            print(f"{name}={value}", file=out)
