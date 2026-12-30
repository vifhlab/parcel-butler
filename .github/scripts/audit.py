"""Looks for known vulnerabilities (CVE) in what the integration installs, declared in manifest.json.

Home Assistant installs it with its own constraints, which change from one version to the next. For each version given
as an argument, the script asks pip what it would install, without installing anything, and checks that list, indirect
dependencies included. It also checks the lowest versions that the manifest accepts: an old installation may keep them.

An old version of Home Assistant can pin a package with a vulnerability that was fixed since. The integration can do
nothing about it, only an update of Home Assistant fixes it: this is a warning, not a failure.

The engine and the browser are not covered: they are images of other projects.

It needs pip-audit and access to the internet. The exit code is 1 if a vulnerability is found.
If one has no fix and does not affect the integration, add its identifier to IGNORED, with the reason.
"""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "custom_components" / "parcel_butler" / "manifest.json"
CONSTRAINTS = "https://raw.githubusercontent.com/home-assistant/core/{}/homeassistant/package_constraints.txt"
IGNORED: list[str] = []


def installed(requirements: list[str], version: str, folder: Path) -> tuple[list[str], set[str]]:
    """What pip would install in this version of Home Assistant, "name==version", and what that version pins itself."""
    constraints, report = folder / "constraints.txt", folder / "report.json"
    # curl tries again when GitHub refuses for a moment (429)
    url = CONSTRAINTS.format(version)
    subprocess.run(["curl", "-fsSL", "--retry", "8", "--retry-max-time", "300", "-o", constraints, url], check=True)
    pip = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--dry-run"]
    subprocess.run([*pip, "--ignore-installed", "--report", report, "-c", constraints, *requirements], check=True)
    found = [item["metadata"] for item in json.loads(report.read_text("utf-8"))["install"]]
    pinned = re.findall(r"^([\w.-]+)==", constraints.read_text("utf-8"), re.MULTILINE)
    return sorted(f"{item['name']}=={item['version']}" for item in found), {canonical(name) for name in pinned}


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def audit(title: str, packages: list[str], folder: Path, accepted: set[str] = frozenset()) -> bool:
    """True if no vulnerability is known, except in the accepted packages, where it is only reported."""
    print(f"\n{title}: {', '.join(packages)}", flush=True)
    listing, report = folder / "packages.txt", folder / "audit.json"
    listing.write_text("\n".join(packages), "utf-8")
    report.unlink(missing_ok=True)
    options = ["--strict", "--no-deps", "--disable-pip", "--progress-spinner", "off", "-f", "json", "-o", report]
    command = [sys.executable, "-m", "pip_audit", *options, "-r", listing]
    done = subprocess.run(command, check=False, capture_output=True, text=True)
    if not report.is_file():
        raise SystemExit(f"pip-audit did not answer:\n{done.stderr}")
    clean = True
    for package in json.loads(report.read_text("utf-8"))["dependencies"]:
        for name in sorted({vuln["id"] for vuln in package["vulns"]} - set(IGNORED)):
            ours = canonical(package["name"]) not in accepted
            clean = clean and not ours
            level, why = ("error", "") if ours else ("warning", " (pinned by this old version of Home Assistant)")
            print(f"::{level}::{title}: {name} in {package['name']} {package['version']}{why}", flush=True)
    return clean


def order(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def main(versions: list[str]) -> int:
    requirements = json.loads(MANIFEST.read_text("utf-8"))["requirements"]
    versions = sorted(set(versions), key=order)
    # The latest stable version, and its beta if there is one: there, every vulnerability counts.
    latest = max((v for v in versions if "b" not in v), key=order)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        clean = [audit("Lowest versions", [r.replace(">=", "==") for r in requirements], folder)]
        for version in versions:
            packages, pinned = installed(requirements, version, folder)
            accepted = pinned if order(version) < order(latest) else set()
            clean.append(audit(f"Home Assistant {version}", packages, folder, accepted))
    return 0 if all(clean) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
