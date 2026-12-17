"""Refresh the public Supra plugin from the release's source.

The plugin people install with `/plugin marketplace add LinusDaniel77/supra-releases`,
`codex plugin marketplace add ...` or the supra.mcpb download is the copy in
plugins/supra-cad here. Its source is plugins/supra-cad in the private source
repository, which changes with the app. Until December 2026 this copy was made by
hand, and it stayed at plugin 0.15.0 while three releases shipped 0.16.0 to 0.18.0.

This copies the source's plugin (without its scripts/, which only work inside the
source repository), sets the version in .claude-plugin/marketplace.json, and, when
the plugin's version changed, says in the README that it needs this release or
later. It never moves the plugin back to an older version.

    python scripts/sync_plugin.py --source <source checkout> --tag v0.101.0
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

PLUGIN = Path("plugins") / "supra-cad"
MARKETPLACE = Path(".claude-plugin") / "marketplace.json"
CODEX_MARKETPLACE = Path(".agents") / "plugins" / "marketplace.json"
README = Path("README.md")
# Where each copy of the plugin's version is written.
VERSION_FILES = (
    Path("manifest.json"),
    Path(".claude-plugin") / "plugin.json",
    Path(".codex-plugin") / "plugin.json",
)
# Only useful inside the source repository; never published.
LEFT_OUT = {"scripts", "__pycache__"}
NEEDS_LINE = re.compile(r"This needs Supra (\d+\.\d+\.\d+) or later\.")


class SyncError(RuntimeError):
    """Something about the source or this repository is not as expected."""


def parse_version(text: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", text):
        raise SyncError(f"{text!r} is not a version like 1.2.3")
    return tuple(int(part) for part in text.split("."))


def plugin_version(plugin_dir: Path) -> str:
    """The plugin's one version, refusing a plugin whose files disagree."""
    versions = {}
    for relative in VERSION_FILES:
        path = plugin_dir / relative
        if not path.is_file():
            raise SyncError(f"{path} is missing")
        versions[str(relative)] = json.loads(path.read_text(encoding="utf-8")).get("version", "")
    found = set(versions.values())
    if len(found) != 1:
        listed = ", ".join(f"{name} says {value or 'nothing'}" for name, value in versions.items())
        raise SyncError(f"The plugin's files disagree on its version: {listed}. Fix the source first.")
    (version,) = found
    parse_version(version)
    return version


def marketplace_version(repo: Path) -> str:
    data = json.loads((repo / MARKETPLACE).read_text(encoding="utf-8"))
    entries = [p for p in data.get("plugins", []) if p.get("name") == "supra-cad"]
    if len(entries) != 1:
        raise SyncError(f"{MARKETPLACE} should list supra-cad once")
    return entries[0]["version"]


def _set_marketplace_version(repo: Path, version: str) -> None:
    path = repo / MARKETPLACE
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    for entry in data["plugins"]:
        if entry.get("name") == "supra-cad":
            entry["version"] = version
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _set_readme_needs(repo: Path, release: str) -> bool:
    path = repo / README
    text = path.read_text(encoding="utf-8")
    if not NEEDS_LINE.search(text):
        raise SyncError(f'{README} has no "This needs Supra X.Y.Z or later." line to update')
    updated = NEEDS_LINE.sub(f"This needs Supra {release} or later.", text, count=1)
    if updated != text:
        path.write_text(updated, encoding="utf-8", newline="")
    return updated != text


def _copy_plugin(source_plugin: Path, target_plugin: Path) -> None:
    if target_plugin.exists():
        shutil.rmtree(target_plugin)
    shutil.copytree(source_plugin, target_plugin, ignore=lambda _dir, names: [n for n in names if n in LEFT_OUT])


def sync(source: Path, repo: Path, tag: str) -> dict:
    """Copy the plugin from `source` into `repo`; return what happened."""
    release = tag[1:] if tag.startswith("v") else tag
    parse_version(release)
    source_plugin = source / PLUGIN
    if not source_plugin.is_dir():
        raise SyncError(f"{source_plugin} does not exist; is --source a checkout of the source repository?")
    for path in (MARKETPLACE, CODEX_MARKETPLACE, README):
        if not (repo / path).is_file():
            raise SyncError(f"{repo / path} is missing; is --repo a checkout of supra-releases?")

    new = plugin_version(source_plugin)
    old = marketplace_version(repo)
    result = {"old": old, "new": new, "release": release, "changed": False, "readme": False}
    if parse_version(new) < parse_version(old):
        result["kept"] = f"The source has plugin {new}, older than the published {old}; nothing was changed."
        return result

    _copy_plugin(source_plugin, repo / PLUGIN)
    _set_marketplace_version(repo, new)
    if new != old:
        result["readme"] = _set_readme_needs(repo, release)
    published = plugin_version(repo / PLUGIN)
    if published != new or marketplace_version(repo) != new:
        raise SyncError(f"After copying, the published plugin says {published}, not {new}")
    result["changed"] = True
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", required=True, type=Path, help="checkout of the source repository")
    parser.add_argument("--repo", default=Path("."), type=Path, help="checkout of supra-releases (default: here)")
    parser.add_argument("--tag", required=True, help="the release this plugin ships with, e.g. v0.101.0")
    args = parser.parse_args(argv)
    try:
        result = sync(args.source, args.repo, args.tag)
    except SyncError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if "kept" in result:
        print(result["kept"])
    elif result["old"] == result["new"]:
        print(f"Plugin {result['new']} copied again from the source of {result['release']}.")
    else:
        print(f"Plugin {result['old']} -> {result['new']}, for Supra {result['release']} and later.")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"old={result['old']}\nnew={result['new']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
