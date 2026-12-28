"""The plugin that collects upcoming removals only keeps what concerns the integration."""

import logging

import pytest

from tests.deprecations import from_log, from_warning


@pytest.mark.parametrize(
    ("logger", "message", "kept"),
    [
        ("homeassistant.helpers.frame", "Detected that custom integration 'parcel_butler' calls x at y", True),
        ("homeassistant.const", "The deprecated constant X was used from parcel_butler. It will be removed", True),
        ("homeassistant.const", "The deprecated constant X was used from another_one.", False),
        ("custom_components.parcel_butler.manager", "Could not read a mailbox", False),
        ("homeassistant.loader", "We found a custom integration parcel_butler which has not been tested", False),
    ],
)
def test_log(logger, message, kept) -> None:
    record = logging.LogRecord(logger, logging.WARNING, "", 0, message, None, None)
    assert (from_log(record) is not None) is kept


@pytest.mark.parametrize(
    ("category", "path", "kept"),
    [
        (DeprecationWarning, "/x/custom_components/parcel_butler/engine.py", True),
        (DeprecationWarning, "/x/site-packages/other/_async.py", False),
        (UserWarning, "/x/custom_components/parcel_butler/engine.py", False),
    ],
)
def test_warning(category, path, kept) -> None:
    assert (from_warning(category, path, 1, "text") is not None) is kept
