"""Нормалізація тексту. Та сама функція обробляє і базу, і запит."""

from __future__ import annotations

import re
import unicodedata

# Літери, які Unicode не розкладає на основу та діакритику.
_LETTERS = str.maketrans(
    {"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i", "ґ": "г"}
)
_APOSTROPHES = re.compile("['’‘ʼ`´ʹ′]")
_SEPARATORS = re.compile(r"[\W_]+")
_FEAT = r"(?:feat|ft|featuring)\b"
# «(with X)» — те саме, що «feat.», але лише в дужках: «Stay with Me» — просто назва.
_FEAT_IN_BRACKETS = re.compile(rf"\s*[(\[]\s*(?:{_FEAT}|with\b)[^)\]]*[)\]]", re.IGNORECASE)
_FEAT_TAIL = re.compile(rf"\s+{_FEAT}[^(\[]*", re.IGNORECASE)
_MAX_TOKEN = 200


def strip_feat(text: str) -> str:
    """«Song (feat. X) [Live]» → «Song [Live]»."""
    return _FEAT_TAIL.sub(" ", _FEAT_IN_BRACKETS.sub("", text)).strip() or text


def normalize(text: str) -> str:
    """Слова малими літерами через пробіл, без діакритики, лапок, тире та «feat.»."""
    text = _APOSTROPHES.sub("", strip_feat(text)).casefold()
    if not text.isascii():
        decomposed = unicodedata.normalize("NFKD", text)
        text = "".join(c for c in decomposed if not unicodedata.combining(c)).translate(_LETTERS)
        text = text.casefold()
    words = _SEPARATORS.sub(" ", text.replace("&", " and ")).split()
    # «A & B», «A and B» та «A, B» — той самий склад виконавців.
    return " ".join([word for word in words if word != "and"] or words)


def normalize_artist(text: str) -> str:
    """Як `normalize`, але «The Beatles» дорівнює «Beatles»."""
    name = normalize(text)
    return name.removeprefix("the ") if name != "the" else name


def squash(normalized: str) -> str:
    """Уся назва одним словом: пошук за ним набагато швидший, ніж за кількома частими."""
    return normalized.replace(" ", "")[:_MAX_TOKEN]
