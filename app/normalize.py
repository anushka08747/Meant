"""Turn recognized text into comparable tokens. Used for comparison only."""

import re

_APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'", "\uff07": "'"})
_DASHES = re.compile(r"[-\u2010-\u2015]+")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3})")
# Keep apostrophes, and keep . : / only between digits ("2.5", "10:30").
_STRIP = re.compile(r"(?<!\d)[.:/]|[.:/](?!\d)|[^\w\s'.:/]|_")

NEGATIONS = frozenset("no not never none nothing without cannot".split())
NUMBER_WORDS = frozenset(
    """
    zero one two three four five six seven eight nine ten eleven twelve
    thirteen fourteen fifteen sixteen seventeen eighteen nineteen
    twenty thirty forty fifty sixty seventy eighty ninety
    hundred thousand million billion dozen half once twice
    first second third fourth fifth sixth seventh eighth ninth tenth
    """.split()
)


def split_display(text: str) -> list[str]:
    """Split on spaces and hyphens, keeping case and punctuation."""
    return _DASHES.sub(" ", text).split()


def normalize_word(text: str) -> str:
    """Normalize one word. Returns "" when it holds no letters or digits."""
    text = _THOUSANDS.sub("", text.translate(_APOSTROPHES).lower())
    return _STRIP.sub("", text).strip("'")


def normalize_text(text: str) -> str:
    return " ".join(w for w in map(normalize_word, split_display(text)) if w)


def is_critical(word: str) -> bool:
    """True if a normalized word is a negation or a number."""
    return (
        word in NEGATIONS
        or word in NUMBER_WORDS
        or word.endswith("n't")
        or any(ch.isdigit() for ch in word)
    )


def critical_words(text: str) -> tuple[str, ...]:
    """The critical words in a phrase, in a form that can be compared."""
    return tuple(sorted(w for w in normalize_text(text).split() if is_critical(w)))
