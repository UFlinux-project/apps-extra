"""Regression tests for updating a pinned Craft APKBUILD."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_release import script


updater = script("update-craft-apps")


class CraftUpdateTests(unittest.TestCase):
    def setUp(self):
        work = self.enterContext(tempfile.TemporaryDirectory())
        self.recipe = Path(work) / "loopcraft" / "APKBUILD"
        self.recipe.parent.mkdir()
        original = updater.RECIPES / "loopcraft" / "APKBUILD"
        self.original = original.read_text()
        self.recipe.write_text(self.original)

    def test_promotes_nightly_to_stable_and_preserves_packaging(self):
        commit = "e" * 40
        checksum = "a" * 128
        with (patch.object(updater, "latest_version", return_value="0.1.1"),
              patch.object(updater, "tagged_commit", return_value=commit),
              patch.object(updater, "validate_archive", return_value=(checksum, None)) as validate):
            updater.update(self.recipe, dry_run=True)
            self.assertEqual(self.recipe.read_text(), self.original)
            validate.assert_called_with(self.recipe, "storytold/loopcraft", commit, "0.1.1")
            updater.update(self.recipe, dry_run=False)
        updated = self.recipe.read_text()
        self.assertIn("pkgver=0.1.1\npkgrel=0\n_tag=v0.1.1\n", updated)
        self.assertIn(f"{checksum}  loopcraft-{commit}.tar.gz", updated)
        self.assertIn('_craft_man=yes', updated)
        self.assertNotIn("_craft_nightly", updated)
        self.assertNotIn("_craft_version", updated)

    def test_app_and_locale_pins_advance_together(self):
        recipe = self.recipe.parent.parent / "wordcraft" / "APKBUILD"
        recipe.parent.mkdir()
        original = (updater.RECIPES / "wordcraft" / "APKBUILD").read_text()
        recipe.write_text(original)
        app_commit, locale_commit = "e" * 40, "f" * 40
        checksum, locale_sum = "a" * 128, "b" * 128
        with (patch.object(updater, "latest_version", return_value="99.0.0"),
              patch.object(updater, "tagged_commit", return_value=app_commit),
              patch.object(updater, "validate_archive", return_value=(checksum, locale_commit)),
              patch.object(updater, "locale_checksum", return_value=locale_sum) as verify):
            updater.update(recipe, dry_run=False)
        verify.assert_called_once_with("wordcraft", locale_commit)
        updated = recipe.read_text()
        self.assertIn(f"_commit={app_commit}\n_craft_i18n_commit={locale_commit}\n", updated)
        self.assertIn(f"{checksum}  wordcraft-{app_commit}.tar.gz\n"
                      f"{locale_sum}  craft-i18n-{locale_commit}.tar.gz", updated)
        self.assertEqual(updated.count(updater.I18N_SOURCE), 1)

    def test_older_stable_release_keeps_nightly(self):
        with (patch.object(updater, "latest_version", return_value="0.1.0"),
              patch.object(updater, "tagged_commit") as resolve):
            updater.update(self.recipe, dry_run=False)
        self.assertEqual(self.recipe.read_text(), self.original)
        resolve.assert_not_called()

    def test_invalid_archive_preserves_recipe(self):
        with (patch.object(updater, "latest_version", return_value="0.1.2"),
              patch.object(updater, "tagged_commit", return_value="e" * 40),
              patch.object(updater, "validate_archive", side_effect=ValueError("broken patch"))):
            with self.assertRaisesRegex(ValueError, "broken patch"):
                updater.update(self.recipe, dry_run=False)
        self.assertEqual(self.recipe.read_text(), self.original)
