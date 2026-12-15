#!/usr/bin/env python3
"""Build Kodi repository zips, addons.xml, and addons.xml.md5."""

import argparse
import hashlib
import os
import shutil
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ADDONS = ("plugin.video.kinoflux", "repository.kinoflux")
EXCLUDE_DIRS = {"__pycache__", ".git", ".github", ".vscode"}
EXCLUDE_EXTS = {".pyc", ".pyo", ".pyd"}
EXCLUDE_FILES = {".DS_Store", "Thumbs.db"}


def _configure_repo_urls(repo_root: Path, github_repo: str) -> None:
    if not github_repo or "/" not in github_repo:
        return
    owner, name = github_repo.split("/", 1)
    xml_path = repo_root / "repository.kinoflux" / "addon.xml"
    text = xml_path.read_text(encoding="utf-8")
    if "__GITHUB_OWNER__" in text or "__GITHUB_REPO__" in text:
        updated = text.replace("__GITHUB_OWNER__", owner).replace("__GITHUB_REPO__", name)
        xml_path.write_text(updated, encoding="utf-8")


def _parse_addon_xml(addon_dir: Path):
    xml_path = addon_dir / "addon.xml"
    raw = xml_path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    addon_id = root.attrib["id"]
    version = root.attrib["version"]
    lines = [
        line for line in raw.splitlines()
        if not line.strip().startswith("<?xml")
    ]
    return addon_id, version, "\n".join(lines).strip()


def _should_skip(rel_parts, filename: str) -> bool:
    if any(part in EXCLUDE_DIRS for part in rel_parts):
        return True
    if filename in EXCLUDE_FILES:
        return True
    if Path(filename).suffix.lower() in EXCLUDE_EXTS:
        return True
    return False


def _zip_addon(addon_dir: Path, dest_zip: Path) -> None:
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(addon_dir):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDE_DIRS)
            root_path = Path(root)
            for fname in sorted(files):
                rel = root_path.relative_to(addon_dir.parent) / fname
                if _should_skip(rel.parts, fname):
                    continue
                zf.write(root_path / fname, rel.as_posix())


def build(repo_root: Path, github_repo: str = "") -> None:
    _configure_repo_urls(repo_root, github_repo)
    zips_root = repo_root / "zips"
    zips_root.mkdir(parents=True, exist_ok=True)

    addon_xml_blocks = []
    for folder in ADDONS:
        addon_dir = repo_root / folder
        if not addon_dir.is_dir():
            continue
        addon_id, version, xml_block = _parse_addon_xml(addon_dir)
        addon_xml_blocks.append(xml_block)

        out_dir = zips_root / addon_id
        out_dir.mkdir(parents=True, exist_ok=True)
        zip_path = out_dir / f"{addon_id}-{version}.zip"
        _zip_addon(addon_dir, zip_path)

        for asset in ("addon.xml", "icon.png", "fanart.jpg"):
            src = addon_dir / asset
            if src.is_file():
                shutil.copy2(src, out_dir / asset)

        print(f"Built {zip_path.relative_to(repo_root)}")

    addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n'
    addons_xml += "\n".join(addon_xml_blocks)
    addons_xml += "\n</addons>\n"

    addons_xml_path = zips_root / "addons.xml"
    addons_xml_path.write_text(addons_xml, encoding="utf-8")

    md5 = hashlib.md5(addons_xml.encode("utf-8")).hexdigest()
    (zips_root / "addons.xml.md5").write_text(md5, encoding="utf-8")
    print(f"Updated zips/addons.xml (md5={md5})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build KinoFlux Kodi repository")
    parser.add_argument(
        "--github-repo",
        default=os.environ.get("GITHUB_REPOSITORY", ""),
        help="Optional owner/repo slug to fill repository.kinoflux/addon.xml placeholders",
    )
    args = parser.parse_args()
    build(Path(__file__).resolve().parent.parent, args.github_repo)


if __name__ == "__main__":
    main()
