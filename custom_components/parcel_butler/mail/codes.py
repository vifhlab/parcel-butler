"""The codes in the subject of a mail, such as the one that opens a locker: not to be shown.

Nothing here depends on Home Assistant.
"""

from __future__ import annotations

import re

# "Your pickup code", "Abholcode", "code de retrait", "código", "codice", "kod odbioru", "koodi", "PIN"...
_WORD = r"\b(?:[^\W\d_]*(?:codes?|kode[nr]?|codici|codice|c[oó]digos?)|kod(?:em|en|u)?|koodi\w*|pin|otp|passwor[dt]|mot de passe)\b"
_CODE = r"(?<![\w-])(?=[a-z\d-]*\d)(?:\d{2,4}(?:[ -]\d{2,4}){1,3}|[a-z\d][a-z\d-]{2,11})(?![\w-])"
# At most a few words in between, in the same sentence.
_AFTER = re.compile(rf"({_WORD}[^\d.!?]{{0,40}}?){_CODE}", re.I)
_BEFORE = re.compile(rf"{_CODE}(\s*(?:[:=–-]|is|est|ist|es|è|er|är|to|jest)\s[^\d.!?]{{0,25}}?{_WORD})", re.I)


def without_code(text: str) -> str:
    """The text with "…" in place of the codes that it announces. Not all of them can be recognized."""
    return _BEFORE.sub(r"…\1", _AFTER.sub(r"\1…", text))
