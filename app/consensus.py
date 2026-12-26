"""Compare several transcriptions of one clip and find the words in doubt.

Pure functions with no I/O. The transcriptions are aligned into a word network
in the style of ROVER. Each slot then holds one vote per transcription.
"""

from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import groupby

from app import config
from app.normalize import is_critical, normalize_word, split_display

EMPTY = ""


@dataclass
class Word:
    text: str
    prob: float | None = None  # only set for the base pass


@dataclass
class Hypothesis:
    words: list[Word]
    temperature: float = 0.0
    no_speech_prob: float = 0.0

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class Token:
    norm: str
    text: str
    prob: float | None = None


@dataclass
class Slot:
    """One position in the sentence. votes[i] belongs to hypothesis i."""

    votes: list[Token | None]

    @property
    def norms(self) -> list[str]:
        return [t.norm if t else EMPTY for t in self.votes]

    def top(self) -> tuple[str, float]:
        """The leading option and its share. Ties go to the earliest vote."""
        norm, count = Counter(self.norms).most_common(1)[0]
        return norm, count / len(self.votes)


@dataclass
class Option:
    text: str
    source: str  # "heard" or "suggested"
    votes: int = 0


@dataclass
class Segment:
    id: str
    type: str  # "locked" or "uncertain"
    words: list[str] = field(default_factory=list)
    options: list[Option] = field(default_factory=list)


@dataclass
class Consensus:
    status: str  # "ready", "choose" or "repeat"
    reason: str | None = None
    segments: list[Segment] = field(default_factory=list)


def tokenize(hypothesis: Hypothesis) -> list[Token]:
    return [
        Token(norm, piece, word.prob)
        for word in hypothesis.words
        for piece in split_display(word.text)
        if (norm := normalize_word(piece))
    ]


def _substitution_cost(slot: Slot, token: Token) -> float:
    options = {n for n in slot.norms if n != EMPTY}
    if token.norm in options:
        return 0.0
    similarity = max(SequenceMatcher(None, o, token.norm).ratio() for o in options)
    return 1 - 0.5 * similarity


def _add_hypothesis(slots: list[Slot], tokens: list[Token], processed: int) -> list[Slot]:
    """Align tokens to the slots and return the slots with one more vote each."""
    rows, cols = len(slots), len(tokens)
    skip = [0.5 if EMPTY in s.norms else 1.0 for s in slots]
    cost = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    move = [[""] * (cols + 1) for _ in range(rows + 1)]

    for i in range(rows + 1):
        for j in range(cols + 1):
            if i == j == 0:
                continue
            choices = []  # in order of preference, since min() keeps the first tie
            if i and j:
                step = _substitution_cost(slots[i - 1], tokens[j - 1])
                choices.append((cost[i - 1][j - 1] + step, "use"))
            if i:
                choices.append((cost[i - 1][j] + skip[i - 1], "skip"))
            if j:
                choices.append((cost[i][j - 1] + 1.0, "insert"))
            cost[i][j], move[i][j] = min(choices, key=lambda c: c[0])

    result = []
    i, j = rows, cols
    while i or j:
        step = move[i][j]
        if step == "insert":
            j -= 1
            result.append(Slot([None] * processed + [tokens[j]]))
            continue
        i -= 1
        if step == "use":
            j -= 1
        result.append(Slot(slots[i].votes + [tokens[j] if step == "use" else None]))
    result.reverse()
    return result


def build_slots(hypotheses: list[Hypothesis]) -> list[Slot]:
    slots = [Slot([token]) for token in tokenize(hypotheses[0])]
    for processed, hypothesis in enumerate(hypotheses[1:], start=1):
        slots = _add_hypothesis(slots, tokenize(hypothesis), processed)
    assert all(len(s.votes) == len(hypotheses) for s in slots)
    return slots


def is_locked(slot: Slot) -> bool:
    top, support = slot.top()
    if support < (config.EMPTY_SUPPORT if top == EMPTY else config.SUPPORT_THRESHOLD):
        return False
    if support < 1.0 and any(is_critical(n) for n in slot.norms):
        return False
    base = slot.votes[0]
    if base and top == EMPTY:
        return False  # the best pass heard a word here, so do not drop it silently
    if base and base.norm == top and base.prob is not None:
        return base.prob >= config.MIN_BASE_PROB
    return True


def _display(slot: Slot, norm: str) -> str:
    return next(t.text for t in slot.votes if t and t.norm == norm)


def _heard_options(slots: list[Slot]) -> list[Option]:
    """Whole phrases, so no option is a mix that nobody transcribed."""
    counts: Counter[str] = Counter()
    display: dict[str, str] = {}
    for votes in zip(*(s.votes for s in slots)):
        tokens = [t for t in votes if t]
        key = " ".join(t.norm for t in tokens)
        counts[key] += 1
        text = " ".join(t.text for t in tokens)
        display.setdefault(key, text.strip(".,!?;:\"\u201c\u201d\u2026 "))
    return [Option(display[key], "heard", n) for key, n in counts.most_common()]


def _label_slots(slots: list[Slot]) -> list[str]:
    """Label each slot "locked", "uncertain", "dropped" or "attached".

    A dropped slot next to an uncertain one is attached to it. Otherwise a pass
    that heard "moderate in" could be shown as just "in". Long runs of extra
    words are left out, since they are usually invented.
    """
    labels = []
    for slot in slots:
        if not is_locked(slot):
            labels.append("uncertain")
        else:
            labels.append("dropped" if slot.top()[0] == EMPTY else "locked")

    start = 0
    for label, run in groupby(list(labels)):
        end = start + len(list(run))
        neighbours = labels[max(start - 1, 0) : start] + labels[end : end + 1]
        if (
            label == "dropped"
            and end - start <= config.MAX_ATTACHED_SLOTS
            and "uncertain" in neighbours
        ):
            labels[start:end] = ["attached"] * (end - start)
        start = end
    return labels


def _build_segments(slots: list[Slot], labels: list[str]) -> list[Segment]:
    kept = [(s, label == "locked") for s, label in zip(slots, labels) if label != "dropped"]
    segments: list[Segment] = []
    for locked, group in groupby(kept, key=lambda pair: pair[1]):
        run, name = [slot for slot, _ in group], f"s{len(segments)}"
        if locked:
            words = [_display(s, s.top()[0]) for s in run]
            segments.append(Segment(name, "locked", words=words))
        else:
            segments.append(Segment(name, "uncertain", options=_heard_options(run)))
    return segments


def find_consensus(hypotheses: list[Hypothesis]) -> Consensus:
    base = hypotheses[0]
    base_length = len(tokenize(base))
    if not base_length or base.no_speech_prob > config.NO_SPEECH_THRESHOLD:
        return Consensus("repeat", "no_speech")

    slots = build_slots(hypotheses)
    labels = _label_slots(slots)
    # Dropped and attached slots do not count, so they cannot dilute the share.
    counts = Counter(labels)
    size = counts["locked"] + counts["uncertain"]
    if not size:
        return Consensus("repeat", "no_speech")

    segments = _build_segments(slots, labels)
    uncertain = sum(s.type == "uncertain" for s in segments)
    share = counts["uncertain"] / size
    long_enough = min(base_length, size) > config.SHORT_UTTERANCE_WORDS
    if uncertain > config.MAX_UNCERTAIN_SEGMENTS or (
        long_enough and share > config.MAX_UNCERTAIN_SHARE
    ):
        return Consensus("repeat", "too_unclear")
    return Consensus("choose" if uncertain else "ready", None, segments)
