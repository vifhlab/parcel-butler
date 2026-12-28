"""Pytest plugin: fails if the integration uses something that is about to be removed.

Home Assistant and Python only warn before removing a function, so the tests stay green. This plugin collects the
warnings about the integration, and only those. Run it on its own:

    python -m pytest -q -p tests.deprecations
"""

import logging
import os
import re

import pytest

DOMAIN = "parcel_butler"
PACKAGE = f"custom_components.{DOMAIN}"
# The wording of homeassistant/helpers/frame.py and homeassistant/helpers/deprecation.py.
NOTICE = re.compile(r"deprecated|Detected that custom integration|will stop working|will be removed", re.I)
FUTURE = (DeprecationWarning, PendingDeprecationWarning, FutureWarning)

found: list[str] = []


def from_log(record: logging.LogRecord) -> str | None:
    """Home Assistant's message, if it announces a removal that concerns the integration."""
    message = record.getMessage()
    ours = DOMAIN in message or record.name.startswith(PACKAGE)
    return message if ours and NOTICE.search(message) else None


def from_warning(category: type[Warning], filename: str, line: int, text: str) -> str | None:
    """Python's warning, if it comes from a file of the integration."""
    path = filename.replace(os.sep, "/")
    if not issubclass(category, FUTURE) or f"custom_components/{DOMAIN}/" not in path:
        return None
    return f"{path[path.index('custom_components/') :]}:{line}: {text}"


def note(message: str | None) -> None:
    if message and message not in found:
        found.append(message)


class Collector(logging.Handler):
    """Set as soon as the plugin loads, to also see the warnings emitted on import."""

    def emit(self, record: logging.LogRecord) -> None:
        note(from_log(record))


def pytest_warning_recorded(warning_message) -> None:
    w = warning_message
    note(from_warning(w.category, w.filename, w.lineno, str(w.message)))


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session) -> None:
    if found and session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter) -> None:
    if not found:
        terminalreporter.write_line("The integration uses nothing that is about to be removed.")
        return
    terminalreporter.section("About to be removed, to fix in the integration")
    for message in found:
        terminalreporter.write_line(message)
        if os.environ.get("GITHUB_ACTIONS"):
            # An annotation fits on one line: it shows at the top of the run's page.
            terminalreporter.write_line(f"::error title=About to be removed::{' '.join(message.split())}")


logging.getLogger().addHandler(Collector())
