"""English and French say the same things, and every key used by the code has a text."""

import json
from pathlib import Path
import re

FOLDER = Path(__file__).parents[1] / "custom_components" / "parcel_butler"
EN, FR = (json.loads((FOLDER / "translations" / f"{lang}.json").read_text("utf-8")) for lang in ("en", "fr"))


def flat(data: dict, path: str = "") -> dict[str, str]:
    out = {}
    for key, value in data.items():
        out |= flat(value, f"{path}{key}.") if isinstance(value, dict) else {path + key: value}
    return out


def test_same_keys() -> None:
    assert flat(EN).keys() == flat(FR).keys()


def test_same_placeholders() -> None:
    english, french = flat(EN), flat(FR)
    for key, text in english.items():
        assert set(re.findall(r"{\w+}", text)) == set(re.findall(r"{\w+}", french[key])), key


def test_every_exception_has_a_text() -> None:
    code = "\n".join(p.read_text("utf-8") for p in FOLDER.glob("*.py"))
    used = set(re.findall(r'translation_domain=DOMAIN, translation_key="(\w+)"', code))
    assert used and used <= EN["exceptions"].keys()


def test_every_action_is_described() -> None:
    declared = set(re.findall(r"^(\w+):", (FOLDER / "services.yaml").read_text("utf-8"), re.M))
    registered = set(re.findall(r'(?:register\(DOMAIN, |DOMAIN, )"(\w+)", \w+,', (FOLDER / "services.py").read_text("utf-8")))
    assert declared == registered == EN["services"].keys()
