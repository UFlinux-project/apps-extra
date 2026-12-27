"""Regression tests for the four-architecture release gate."""
import importlib.util
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


matrix = script("ci-matrix")
collector = script("collect-packages")


class ReleaseTests(unittest.TestCase):
    def test_build_date_matches_nightly_tag_even_when_built_later(self):
        recipes = ROOT / "aports/apps"
        shell = """
            set -eu
            export SOURCE_DATE_EPOCH=1797903845
            startdir=$1
            CTARGET=x86_64-alpine-linux-musl
            srcdir=$2
            . "$startdir/APKBUILD"
            _craft_nightly=$3
            if [ -n "${_craft_i18n_commit:-}" ]; then
                locale_dir="$srcdir/craft-i18n-$_craft_i18n_commit/locales/fr"
                mkdir -p "$locale_dir"
                echo catalog >"$locale_dir/$pkgname.tsv"
            fi
            size_profile() { :; }
            cargo() {
                prefix=$(printf '%s' "$pkgname" | tr '[:lower:]' '[:upper:]')
                printenv "${prefix}_BUILD_DATE"
            }
            build
            _craft_release_date
        """
        for package, nightly, date, builds in (
            ("loopcraft", "v0.1.1-nightly.20261221.1.1.g123456789abc", "2026-12-21", 2),
            ("stencilcraft", "v0.1.0-nightly.20261221.2.1.g123456789abc", "2026-12-21", 1),
            ("stencilcraft", "", "2026-12-22", 1),
        ):
            with self.subTest(package=package, nightly=nightly):
                with tempfile.TemporaryDirectory() as work:
                    result = subprocess.check_output(
                        ["sh", "-c", shell, "test", str(recipes / package), work, nightly],
                        text=True,
                    )
                self.assertEqual(result.splitlines(), [date] * (builds + 1))

    def test_pinned_locales_are_required_before_cargo_runs(self):
        shell = """
            set -eu
            startdir=$1
            CTARGET=aarch64-alpine-linux-musl
            srcdir=$2
            . "$startdir/APKBUILD"
            size_profile() { :; }
            cargo() {
                test "$CRAFT_I18N_REQUIRED" = 1
                test "$CRAFT_I18N_DIR" = "$srcdir/craft-i18n-$_craft_i18n_commit"
            }
            if (build); then exit 1; fi
            locale_dir="$srcdir/craft-i18n-$_craft_i18n_commit/locales/de"
            mkdir -p "$locale_dir"
            echo catalog >"$locale_dir/$pkgname.tsv"
            build
        """
        with tempfile.TemporaryDirectory() as work:
            subprocess.run(["sh", "-c", shell, "test", str(ROOT / "aports/apps/wordcraft"), work],
                           check=True, capture_output=True)

    def test_matrix_has_every_recipe_on_each_architecture(self):
        names = matrix.select("")
        self.assertEqual(len(names), 24)
        self.assertIn("boxcraft", names)
        self.assertNotIn("artcraft-launcher", names)
        self.assertIn("horizonmc", names)
        self.assertEqual(len(matrix.matrix(names)["include"]), 96)
        with self.assertRaisesRegex(SystemExit, "Unknown recipes"):
            matrix.select("artcraft-launcher")

    def test_collection_requires_all_architectures_and_both_horizon_packages(self):
        recipe = (ROOT / "aports/apps/horizonmc/APKBUILD").read_text()
        version = re.search(r"^pkgver=(.+)$", recipe, re.M)[1]
        revision = re.search(r"^pkgrel=(.+)$", recipe, re.M)[1]
        release = f"{version}-r{revision}"
        names = ("horizonmc", "horizonmc-client")

        def metadata(path):
            name = path.name.removesuffix(f"-{release}.apk")
            arch = path.parent.name.removeprefix("apk-").removesuffix("-horizonmc")
            return {"name": name, "version": release, "arch": arch, "origin": "horizonmc"}

        with tempfile.TemporaryDirectory() as work, patch.object(collector, "metadata", metadata):
            root = Path(work)
            spool, out = root / "spool", root / "out"
            for arch in matrix.ARCHES:
                shard = spool / f"apk-{arch}-horizonmc"
                shard.mkdir(parents=True)
                for name in names:
                    (shard / f"{name}-{release}.apk").touch()
                    (shard / f"{name}-{release}.pub").touch()
            missing = spool / f"apk-riscv64-horizonmc/horizonmc-client-{release}.apk"
            missing.unlink()
            with self.assertRaisesRegex(ValueError, "missing matching HorizonMC client"):
                collector.collect(spool, out, ["horizonmc"])
            self.assertFalse(out.exists())
            missing.touch()
            collector.collect(spool, out, ["horizonmc"])
            self.assertEqual(len(list(out.glob("*/*.apk"))), 8)
