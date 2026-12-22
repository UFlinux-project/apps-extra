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
              patch.object(updater, "validate_archive", return_value=checksum) as validate):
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
