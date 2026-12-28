"""Prints, as JSON, the Home Assistant versions to test, depending on what started the tests.

- A change to the code: the oldest supported version (hacs.json) and the one in requirements_test.txt.
- Every night (schedule): the latest stable version, and the beta if there is a newer one.
- By hand (workflow_dispatch), so before each release: all of the above, plus the last patch version of every
  month since the oldest supported version.

Reads the PyPI record of pytest-homeassistant, which has the number of Home Assistant, on standard input. That plugin
starts with 2026.11; earlier versions have their own, numbered differently (see OLDER).
"""

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
NEW_PLUGIN = "pytest-homeassistant"
OLD_PLUGIN = "pytest-homeassistant-custom-component"
# Home Assistant version -> version of the old plugin that installs it. These months are over: the list is final.
# Shorten it when the oldest supported version (hacs.json) goes up.
OLDER = {
    "2025.12.0": "0.13.298",
    "2025.12.4": "0.13.301",
    "2026.1.3": "0.13.308",
    "2026.2.3": "0.13.316",
    "2026.3.4": "0.13.320",
    "2026.4.4": "0.13.325",
    "2026.5.4": "0.13.333",
    "2026.6.4": "0.13.340",
    "2026.7.4": "0.13.348",
    "2026.8.3": "0.13.357",
    "2026.9.4": "0.13.367",
    "2026.10.4": "0.13.375",
}
PYTHON_314 = (2026, 3, 0, 0)  # Home Assistant requires Python 3.14 from there on, 3.13 before.
STABLE = 10_000  # A stable version comes after all its betas.


def key(version: str) -> tuple[int, int, int, int] | None:
    """Sort key of a number such as 2026.12.3 or 2026.12.0b5, None for another format."""
    found = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:b(\d+))?", version)
    if not found:
        return None
    year, month, patch, beta = found.groups()
    return int(year), int(month), int(patch), STABLE if beta is None else int(beta)


def details(version: str) -> dict[str, str]:
    """What to install to test this version."""
    plugin = f"{OLD_PLUGIN}=={OLDER[version]}" if version in OLDER else f"{NEW_PLUGIN}=={version}"
    return {"version": version, "plugin": plugin, "python": "3.14" if key(version) >= PYTHON_314 else "3.13"}


def choose(releases: dict, event: str, oldest: str, current: str) -> list[dict[str, str]]:
    """The versions to test: the name shown and the number to install."""
    available = {v for v, files in releases.items() if key(v) and any(not f["yanked"] for f in files)}
    known = sorted((key(v), v) for v in available | set(OLDER))
    stable = [item for item in known if item[0][3] == STABLE]
    base = [(oldest, oldest), ("current", current)]
    nightly = [("latest", stable[-1][1])]
    if known[-1] > stable[-1]:
        nightly.append(("beta", known[-1][1]))
    # Sorted, the versions of a month replace each other: the last patch version remains.
    months = {k[:2]: v for k, v in stable if k >= key(oldest)}
    if event == "schedule":
        chosen = nightly
    elif event == "workflow_dispatch":
        done = {version for _, version in base + nightly}
        chosen = base + [(v, v) for v in months.values() if v not in done] + nightly
    else:
        chosen = base
    return [{"homeassistant": name, **details(version)} for name, version in chosen]


if __name__ == "__main__":
    minimum = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))["homeassistant"]
    pinned = re.search(r"^pytest-homeassistant==(\S+)", (ROOT / "requirements_test.txt").read_text("utf-8"), re.M)
    print(json.dumps(choose(json.load(sys.stdin)["releases"], sys.argv[1], minimum, pinned[1])))
