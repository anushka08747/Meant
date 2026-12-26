import pytest

from app.normalize import critical_words, is_critical, normalize_text, normalize_word


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Medicine,", "medicine"),
        ("don\u2019t", "don't"),
        ("'hello'", "hello"),
        ("...", ""),
        ("2.5.", "2.5"),
        ("10:30", "10:30"),
        ("1,000", "1000"),
        ("$5", "5"),
    ],
)
def test_normalize_word(raw, expected):
    assert normalize_word(raw) == expected


def test_normalize_text():
    assert normalize_text("  I  don\u2019t want twenty-five, thanks! ") == "i don't want twenty five thanks"


def test_contractions_are_not_expanded():
    assert normalize_text("I'm") != normalize_text("I am")


@pytest.mark.parametrize("word", ["not", "cannot", "can't", "without", "two", "20", "5mg"])
def test_critical(word):
    assert is_critical(word)


@pytest.mark.parametrize("word", ["know", "medicine", "want", "note", ""])
def test_not_critical(word):
    assert not is_critical(word)


def test_critical_words_ignore_order_and_case():
    assert critical_words("Not two") == critical_words("two, not") == ("not", "two")
