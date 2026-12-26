import asyncio
import json
import time

import pytest

pytest.importorskip("pydantic")

from app import config, suggest
from app.consensus import Option, find_consensus
from tests.helpers import fixture


def heard(*texts):
    return [Option(t, "heard", len(texts) - i) for i, t in enumerate(texts)]


def merged(options, suggested):
    result, shown = suggest.merge_options(options, suggested)
    return [o.text for o in result], shown


def gaps_reply(**gaps):
    return json.dumps({"gaps": [{"id": k, "options": v} for k, v in gaps.items()]})


def run_gaps(name="medicine", phrasebook=(), context=""):
    segments = find_consensus(fixture(name)).segments
    options, available = asyncio.run(suggest.suggest_gaps(segments, list(phrasebook), context))
    return {k: [o.text for o in v[0]] for k, v in options.items()}, available


def test_top_heard_option_stays_first_and_two_are_shown():
    texts, shown = merged(heard("medicine", "machine", "madison"), ["medication"])
    assert (texts, shown) == (["medicine", "medication", "machine", "madison"], 2)


def test_labels_come_from_the_code():
    options, _ = suggest.merge_options(heard("medicine", "machine"), ["Machine.", "medication"])
    assert [(o.text, o.source) for o in options] == [
        ("medicine", "heard"),
        ("machine", "heard"),
        ("medication", "suggested"),
    ]


@pytest.mark.parametrize(
    "bad",
    ["", "   ", "elephant", "medicine one two three four five", "not medicine", "two medicine"],
)
def test_bad_suggestions_are_dropped(bad):
    assert merged(heard("medicine", "machine"), [bad])[0] == ["medicine", "machine"]


def test_suggestion_cannot_remove_a_negation():
    assert "want" not in merged(heard("not want", "not wait"), ["want"])[0]


def test_every_negation_or_number_variant_is_shown():
    texts, shown = merged(heard("two", "ten", "to"), ["too"])
    assert set(texts[:shown]) >= {"two", "ten", "to"}
    texts, shown = merged(heard("want", "wand", "do not want"), ["wanted"])
    assert "do not want" in texts[:shown]


def test_duplicates_are_removed():
    assert merged(heard("medicine"), ["Medicine", "medication", "medication!"])[0] == [
        "medicine",
        "medication",
    ]


def test_no_word_can_be_an_option():
    assert merged(heard("please", ""), [])[0] == ["please", ""]


def test_unknown_gap_ids_are_ignored(gemini):
    gemini(gaps_reply(s0=["You need"], s9=["hello"], s1=["medication"]))
    options, available = run_gaps()
    assert options == {"s1": ["medicine", "medication", "machine", "madison"]} and available


def test_locked_words_are_sent_as_fixed_text(gemini):
    sent = gemini(gaps_reply())
    run_gaps(phrasebook=["  Call my   sister "], context="At home")
    assert sent[0] == {
        "sentence": "I need my {{s1}} from the kitchen.",
        "gaps": [{"id": "s1", "heard": ["medicine", "machine", "madison"]}],
        "phrasebook": ["Call my sister"],
        "context": "At home",
        "corrections": [],
    }


def test_phrasebook_and_context_are_limited(gemini):
    sent = gemini(gaps_reply())
    run_gaps(phrasebook=["x" * 500] * 80, context="y" * 900)
    assert len(sent[0]["phrasebook"]) == config.MAX_PHRASES
    assert len(sent[0]["phrasebook"][0]) == config.MAX_PHRASE_CHARS
    assert len(sent[0]["context"]) == config.MAX_CONTEXT_CHARS


HEARD_ONLY = {"s1": ["medicine", "machine", "madison"]}


@pytest.mark.parametrize("reply", ["not json", "", '{"gaps": 3}', RuntimeError("api down")])
def test_failure_falls_back_to_heard_words_after_one_retry(gemini, reply):
    sent = gemini(reply)
    assert run_gaps() == (HEARD_ONLY, False)
    assert len(sent) == 2


def test_retry_can_succeed(gemini):
    gemini(RuntimeError("busy"), gaps_reply(s1=["medication"]))
    options, available = run_gaps()
    assert available and "medication" in options["s1"]


def test_timeout_covers_every_attempt(gemini, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_TIMEOUT_SECONDS", 0.05)
    gemini(lambda: asyncio.sleep(5))
    start = time.perf_counter()
    assert run_gaps() == (HEARD_ONLY, False)
    assert time.perf_counter() - start < 1


def test_missing_key_makes_no_call():
    assert run_gaps() == (HEARD_ONLY, False)


def run_sentences(current, hypotheses):
    return asyncio.run(suggest.suggest_sentences(current, hypotheses, [], ""))


def test_other_sentences_are_checked(gemini):
    current = "I name my medicine"
    good = ["I need my medicine", "I need two medicine", "I named my medicine"]
    gemini(json.dumps({"sentences": ["", "i name my medicine!", "Completely unrelated gibberish", *good]}))
    found, available = run_sentences(current, [current])
    assert available
    assert [(s.text, s.changes_critical) for s in found] == [
        ("I need my medicine", False),
        ("I need two medicine", True),
    ]


def test_lost_negation_is_marked(gemini):
    gemini(json.dumps({"sentences": ["I do want the pill"]}))
    found, _ = run_sentences("I do not want the pill", ["I do not want the pill"])
    assert found[0].changes_critical


def test_other_sentences_without_gemini():
    assert run_sentences("I name my medicine", ["I name my medicine"]) == ([], False)
