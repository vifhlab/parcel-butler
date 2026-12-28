"""Prepares a release: the zip that the Marketplace and HACS install, and the release notes.

The zip holds exactly the integration's folder as it is in the commit, without a parent folder: that is what
zip_release in hacs.json expects. Everything is checked here, because nobody could install a release whose zip is
missing or wrong. GitHub also counts the downloads of this zip.

Usage: python package.py <output folder>. Writes version, zip and beta to GITHUB_OUTPUT if it exists.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
FOLDER = "custom_components/parcel_butler"
NOTES = ".github/release_notes.md"


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True, text=True).stdout


def committed(path: str) -> str:
    """The content of a file in the commit, not on disk."""
    return git("show", f"HEAD:{path}")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"::error::{message}")


def main(output: Path) -> None:
    version = json.loads(committed(f"{FOLDER}/manifest.json"))["version"]
    hacs = json.loads(committed("hacs.json"))
    name = hacs.get("filename") or ""
    check(hacs.get("zip_release") is True and name.endswith(".zip"), "hacs.json does not ask for a zip")
    check(f"\n## [{version}] - " in committed("CHANGELOG.md"), f"CHANGELOG.md has no section {version}")

    # The first line says which version the notes were written for.
    first, _, notes = committed(NOTES).partition("\n")
    check(first == f"<!-- {version} -->", f"{NOTES} is not written for version {version}")
    check(bool(notes.strip()), f"{NOTES} is empty")

    output.mkdir(parents=True, exist_ok=True)
    package = output / name
    git("archive", "--format=zip", f"--output={package.resolve()}", f"HEAD:{FOLDER}")
    with zipfile.ZipFile(package) as archive:
        check(archive.testzip() is None, "the zip is damaged")
        packed = {member for member in archive.namelist() if not member.endswith("/")}
        expected = set(git("-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", f"HEAD:{FOLDER}").splitlines())
        check(packed == expected, f"the zip does not hold the right files: {sorted(packed ^ expected)}")
        check(json.loads(archive.read("manifest.json"))["version"] == version, "the zip does not have the right version")
    (output / "notes.md").write_text(notes.strip() + "\n", encoding="utf-8")

    print(f"{name}: {len(packed)} files, {package.stat().st_size // 1024} KB, version {version}")
    if target := os.environ.get("GITHUB_OUTPUT"):
        with open(target, "a", encoding="utf-8") as file:
            file.write(f"version={version}\nzip={name}\nbeta={'true' if '-' in version else 'false'}\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
