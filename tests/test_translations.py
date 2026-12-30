"""Every language says the same things, and every key used by the code has a text."""

import json
from pathlib import Path
import re

import pytest

FOLDER = Path(__file__).parents[1] / "custom_components" / "parcel_butler"
TEXTS = {path.stem: json.loads(path.read_text("utf-8")) for path in (FOLDER / "translations").glob("*.json")}
EN = TEXTS["en"]
CARD = (FOLDER / "www" / "parcel-butler-card.js").read_text("utf-8")


def flat(data: dict, path: str = "") -> dict[str, str]:
    out = {}
    for key, value in data.items():
        out |= flat(value, f"{path}{key}.") if isinstance(value, dict) else {path + key: value}
    return out


def card_texts() -> dict[str, dict[str, str]]:
    """The texts of the card, read from its TEXT constant."""
    source = re.search(r"const TEXT = ({.*?^});", CARD, re.S | re.M)[1]
    return {lang: flat(texts) for lang, texts in json.loads(re.sub(r",(\s*})", r"\1", re.sub(r"([{,]\s*)(\w+):", r'\1"\2":', source))).items()}


def test_languages() -> None:
    assert TEXTS.keys() == card_texts().keys() == {"de", "en", "es", "fr", "it"}


@pytest.mark.parametrize("lang", sorted(TEXTS.keys() - {"en"}))
def test_same_keys(lang: str) -> None:
    assert flat(EN).keys() == flat(TEXTS[lang]).keys()


@pytest.mark.parametrize("lang", sorted(TEXTS.keys() - {"en"}))
def test_same_placeholders(lang: str) -> None:
    other = flat(TEXTS[lang])
    for key, text in flat(EN).items():
        assert sorted(re.findall(r"{\w+}", text)) == sorted(re.findall(r"{\w+}", other[key])), key


@pytest.mark.parametrize("lang", sorted(TEXTS))
def test_same_settings_when_adding_and_later(lang: str) -> None:
    """Home Assistant wants these texts once per form."""
    settings = TEXTS[lang]["options"]["step"]["init"]
    steps = TEXTS[lang]["config"]["step"]
    for part in ("data", "data_description"):
        assert steps["user"][part] == settings[part]
        own = {k: v for k, v in steps["manual"][part].items() if not k.startswith("engine_")}
        assert own == {k: v for k, v in settings[part].items() if k not in ("browser", "postal_union")}


def test_card_same_keys() -> None:
    texts = card_texts()
    for lang, other in texts.items():
        assert other.keys() == texts["en"].keys(), lang
        assert all(other.values()), lang


def test_every_exception_has_a_text() -> None:
    code = "\n".join(p.read_text("utf-8") for p in FOLDER.glob("*.py"))
    used = set(re.findall(r'translation_domain=DOMAIN, translation_key="(\w+)"', code))
    assert used and used <= EN["exceptions"].keys()


def test_every_action_is_described() -> None:
    declared = set(re.findall(r"^(\w+):", (FOLDER / "services.yaml").read_text("utf-8"), re.M))
    registered = set(re.findall(r'(?:register\(DOMAIN, |DOMAIN, )"(\w+)", \w+,', (FOLDER / "services.py").read_text("utf-8")))
    assert declared == registered == EN["services"].keys()


@pytest.mark.parametrize("lang", sorted(TEXTS))
def test_no_address_in_the_texts(lang: str) -> None:
    """Home Assistant refuses them: they go in the placeholders."""
    assert not [key for key, text in flat(TEXTS[lang]).items() if re.search(r"https?://\w", text)]
