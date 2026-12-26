import json
from pathlib import Path

from app.consensus import Hypothesis, Word

FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures" / "hypotheses.json").read_text(encoding="utf-8")
)


def make(texts, base_prob=0.9, no_speech_prob=0.02):
    """Build hypotheses. Only the first one carries word probabilities."""
    return [
        Hypothesis([Word(w, None if i else base_prob) for w in text.split()], 0.2 * i, no_speech_prob)
        for i, text in enumerate(texts)
    ]


def fixture(name):
    return make(**FIXTURES[name])
