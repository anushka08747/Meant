"""The scoring behind the evaluation, checked by hand-worked examples."""

from eval.run_eval import align, measure, report, score, words


def seg(*options, locked=False, shown=2):
    return {"locked": locked, "options": list(options), "shown": shown}


def test_align_counts_edits_and_marks_words():
    assert align(words("I need my medicine."), words("i need my medicine")) == (0, [True] * 4)
    assert align(["a", "x", "c"], ["a", "b", "c"]) == (1, [True, False, True])
    assert align(["a", "b", "c"], ["a", "c"]) == (1, [True, False, True])
    assert align([], ["a", "b"]) == (2, [])
    assert align(["a"], []) == (1, [False])
    # Two edits either way: the alignment that keeps a match is used.
    assert align(["b", "a"], ["a", "c"]) == (2, [False, True])


def test_score_first_best_and_shown():
    segments = [seg("I need my", locked=True), seg("machine", "Madison", "medicine")]
    result = score(segments, words("I need my medicine"))
    assert (result["C"], result["D"], result["D_shown"]) == (1, 0, 1)
    assert (result["locked"], result["locked_wrong"], result["questions"]) == (3, 0, 1)


def test_score_finds_wrong_locked_words():
    segments = [seg("He is definitely not", locked=True), seg("a bubble", "above us")]
    result = score(segments, words("He is definitely a notch above us"))
    assert result["D"] == 2
    assert (result["locked_wrong"], result["locked_critical"], result["locked_critical_wrong"]) == (1, 1, 1)


def clip(status, segments, heard="I need machine", rewrite="I need medicine"):
    return {
        "speaker": "S1",
        "reference": "I need medicine",
        "seconds": 2.0,
        "rewrite": rewrite,
        "response": {
            "status": status, "segments": segments, "hypotheses": [heard], "suggestions_available": True,
        },
    }


ASKED = [
    {"type": "locked", "words": ["I", "need"]},
    {"type": "uncertain", "shown": 2, "options": [{"text": "machine"}, {"text": "medicine"}]},
]
SETTINGS = {
    "WHISPER_MODEL": "m", "WHISPER_DEVICE": "cpu", "WHISPER_COMPUTE_TYPE": "int8", "TEMPERATURES": [0] * 5,
    "GEMINI_MODEL": "g", "SUPPORT_THRESHOLD": 0.8, "MIN_BASE_PROB": 0.45,
    "MAX_UNCERTAIN_SEGMENTS": 2, "MAX_UNCERTAIN_SHARE": 0.5,
}


def test_a_failed_rewrite_counts_as_the_transcript():
    assert measure(clip("choose", ASKED, rewrite=None))["B"] == 1


def test_report_leaves_repeats_out_of_the_kept_clips():
    clips = [clip("choose", ASKED), clip("repeat", [], heard="moo", rewrite="moo")]
    text = report({"date": "2026-01-01", "settings": SETTINGS, "clips": clips})
    assert "| A. Whisper only | 33.3% (1 of 3) | 66.7% (4 of 6) |" in text
    assert "| D. Meant, best option (upper limit) | 0.0% (0 of 3) | not applicable |" in text
    assert "asked for a repeat (2 clips, 1 speakers) | 50.0% (1 of 2) |" in text
    assert "(1 clips) | 100.0% (3 of 3) |" in text
    assert "every word right | 0.0% (0 of 1) |" in text
    assert "C made more word errors than B" in text  # bad news is reported
    assert "\u2014" not in text


def test_report_when_every_clip_is_a_repeat():
    text = report({"date": "2026-01-01", "settings": SETTINGS, "clips": [clip("repeat", [])]})
    assert "| C. Meant, always the first option | none |" in text
