import json
from pathlib import Path
import tempfile
import unittest

import sync_plugin
from sync_plugin import SyncError, sync

HERE = Path(__file__).resolve().parents[1]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _plugin(root: Path, version: str, *, codex_version: str | None = None, extra: str = "") -> None:
    plugin = root / "plugins" / "supra-cad"
    _write(plugin / "manifest.json", json.dumps({"name": "supra", "version": version}))
    _write(plugin / ".claude-plugin" / "plugin.json", json.dumps({"name": "supra-cad", "version": version}))
    _write(plugin / ".codex-plugin" / "plugin.json",
           json.dumps({"name": "supra-cad", "version": codex_version or version}))
    _write(plugin / "skills" / "supra-cad" / "SKILL.md", f"skill {version}{extra}\n")
    _write(plugin / "scripts" / "sync_skill.py", "# source-only\n")


def _releases(root: Path, version: str, needs: str = "0.90.0") -> None:
    _plugin(root, version)
    (root / "plugins" / "supra-cad" / "scripts" / "sync_skill.py").unlink()
    (root / "plugins" / "supra-cad" / "scripts").rmdir()
    _write(root / ".claude-plugin" / "marketplace.json", json.dumps(
        {"name": "supra", "plugins": [{"name": "supra-cad", "source": "./plugins/supra-cad", "version": version}]},
        indent=2) + "\n")
    _write(root / ".agents" / "plugins" / "marketplace.json", "{}\n")
    _write(root / "README.md", f"Intro.\n\nYour own plan. This needs Supra {needs} or later.\n\nMore.\n")


class SyncsThePlugin(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.source, self.repo = base / "source", base / "releases"
        _releases(self.repo, "0.15.0")

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_newer_plugin_is_copied_without_its_scripts_and_the_readme_names_this_release(self):
        _plugin(self.source, "0.18.0")
        result = sync(self.source, self.repo, "v0.101.0")
        self.assertTrue(result["changed"])
        plugin = self.repo / "plugins" / "supra-cad"
        self.assertEqual(sync_plugin.plugin_version(plugin), "0.18.0")
        self.assertEqual(sync_plugin.marketplace_version(self.repo), "0.18.0")
        self.assertFalse((plugin / "scripts").exists())
        self.assertEqual((plugin / "skills" / "supra-cad" / "SKILL.md").read_text(), "skill 0.18.0\n")
        self.assertIn("This needs Supra 0.101.0 or later.", (self.repo / "README.md").read_text())

    def test_a_file_the_source_dropped_is_dropped_here_too(self):
        stale = self.repo / "plugins" / "supra-cad" / "old.txt"
        _write(stale, "gone\n")
        _plugin(self.source, "0.16.0")
        sync(self.source, self.repo, "v0.91.0")
        self.assertFalse(stale.exists())

    def test_the_same_version_again_keeps_the_readme_release(self):
        _plugin(self.source, "0.15.0", extra=" fixed")
        result = sync(self.source, self.repo, "v0.95.0")
        self.assertTrue(result["changed"])
        self.assertFalse(result["readme"])
        self.assertIn("This needs Supra 0.90.0 or later.", (self.repo / "README.md").read_text())
        self.assertIn("fixed", (self.repo / "plugins/supra-cad/skills/supra-cad/SKILL.md").read_text())

    def test_an_older_plugin_never_replaces_a_newer_one(self):
        _plugin(self.source, "0.9.0")
        result = sync(self.source, self.repo, "v0.80.0")
        self.assertFalse(result["changed"])
        self.assertIn("kept", result)
        self.assertEqual(sync_plugin.plugin_version(self.repo / "plugins" / "supra-cad"), "0.15.0")
        self.assertEqual(sync_plugin.marketplace_version(self.repo), "0.15.0")

    def test_versions_compare_as_numbers(self):
        _plugin(self.source, "0.100.0")
        _releases(self.repo, "0.99.0")
        self.assertTrue(sync(self.source, self.repo, "v0.100.0")["changed"])

    def test_refuses_a_source_whose_files_disagree(self):
        _plugin(self.source, "0.18.0", codex_version="0.17.0")
        with self.assertRaisesRegex(SyncError, "disagree"):
            sync(self.source, self.repo, "v0.101.0")
        self.assertEqual(sync_plugin.marketplace_version(self.repo), "0.15.0")

    def test_refuses_a_tag_that_is_not_a_version(self):
        _plugin(self.source, "0.18.0")
        with self.assertRaises(SyncError):
            sync(self.source, self.repo, "latest")


class ThePublishedCopy(unittest.TestCase):
    def test_every_version_in_this_repository_agrees(self):
        version = sync_plugin.plugin_version(HERE / "plugins" / "supra-cad")
        self.assertEqual(sync_plugin.marketplace_version(HERE), version)
        self.assertFalse((HERE / "plugins" / "supra-cad" / "scripts").exists())


if __name__ == "__main__":
    unittest.main()
