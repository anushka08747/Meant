import pytest

from app.consensus import build_slots, find_consensus
from tests.helpers import FIXTURES, fixture, make


def shape(result):
    """Locked segments as text, uncertain segments as a list of options."""
    return [
        " ".join(s.words) if s.type == "locked" else [o.text for o in s.options]
        for s in result.segments
    ]


def test_full_agreement_is_ready():
    result = find_consensus(fixture("all_agree"))
    assert (result.status, shape(result)) == ("ready", ["I need my medicine."])


def test_only_the_changing_word_is_uncertain():
    result = find_consensus(fixture("medicine"))
    assert result.status == "choose"
    assert shape(result) == ["I need my", ["medicine", "machine", "madison"], "from the kitchen."]
    assert [o.votes for o in result.segments[1].options] == [3, 1, 1]


def test_negation_needs_full_agreement():
    result = find_consensus(fixture("negation"))
    assert shape(result) == ["I do", ["not", ""], "want the pills."]


def test_negation_heard_once_is_shown():
    result = find_consensus(make(["i do want it"] * 4 + ["i do not want it"]))
    assert shape(result) == ["i do", ["", "not"], "want it"]


def test_number_needs_full_agreement():
    assert shape(find_consensus(fixture("number"))) == ["Take", ["two", "ten"], "pills."]


def test_word_heard_once_is_dropped():
    result = find_consensus(fixture("extra_word"))
    assert (result.status, shape(result)) == ("ready", ["Call my sister."])


def test_low_probability_is_uncertain():
    result = find_consensus(fixture("low_probability"))
    assert (result.status, shape(result)) == ("choose", [["Water"]])


@pytest.mark.parametrize(
    "name, reason",
    [
        ("too_unclear", "too_unclear"),
        ("many_gaps", "too_unclear"),
        ("rambling", "too_unclear"),
        ("no_speech", "no_speech"),
        ("high_no_speech", "no_speech"),
    ],
)
def test_repeat(name, reason):
    result = find_consensus(fixture(name))
    assert (result.status, result.reason, result.segments) == ("repeat", reason, [])


def test_adjacent_gaps_offer_whole_phrases_only():
    result = find_consensus(fixture("adjacent"))
    assert shape(result) == ["Please bring the", ["blue cup", "new cap"], "to me"]


def test_short_utterance_is_asked_about():
    result = find_consensus(make(["water", "walter", "what her", "water", "order"]))
    assert result.status == "choose"


def test_input_is_not_modified_and_result_is_stable():
    hypotheses = fixture("medicine")
    assert find_consensus(hypotheses) == find_consensus(hypotheses)


@pytest.mark.parametrize("name", FIXTURES)
def test_every_slot_has_one_vote_per_hypothesis(name):
    hypotheses = fixture(name)
    slots = build_slots(hypotheses)
    assert all(len(s.votes) == len(hypotheses) for s in slots)
    for i, hypothesis in enumerate(hypotheses):  # and no word is lost or moved
        assert [s.votes[i].text for s in slots if s.votes[i]] == hypothesis.text.split()


def test_dropped_word_next_to_a_gap_stays_in_its_phrase():
    texts = ["to be monitoring his language"] * 3 + ["to be moderate in his language"] * 1
    result = find_consensus(make([*texts, "to be mother his language"]))
    assert shape(result) == ["to be", ["monitoring", "moderate in", "mother"], "his language"]


def test_word_from_the_base_pass_is_never_dropped_silently():
    result = find_consensus(make(["call my sister please"] + ["call my sister"] * 4))
    assert shape(result) == ["call my sister", ["", "please"]]


def test_cut_off_passes_do_not_hide_the_rest_of_the_sentence():
    texts = ["bright sand and shimmers on the ocean"] + ["price and"] * 4
    assert find_consensus(make(texts)).status == "repeat"
