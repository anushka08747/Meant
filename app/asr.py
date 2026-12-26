"""Speech recognition: one audio clip in, several transcriptions out.

Run `python -m app.asr clip.wav [more.wav ...]` to inspect the passes.
Audio is decoded in memory and is never written to disk.
"""

import io
import json
import sys
import threading
import time
from pathlib import Path

from app import config
from app.consensus import Hypothesis, Word, find_consensus

_model = None
_lock = threading.Lock()  # one clip at a time


class AudioError(ValueError):
    """The clip cannot be used. The message is safe to show to the user."""


def _create_model():
    from faster_whisper import WhisperModel

    class CachedEncoderModel(WhisperModel):
        """Encodes each stretch of audio once and reuses it for every pass.

        Encoding takes most of the time and does not depend on temperature.
        """

        encoded: dict = {}  # replaced after every clip

        def encode(self, features):
            key = features.tobytes()
            if key not in self.encoded:
                self.encoded[key] = super().encode(features)
            return self.encoded[key]

    return CachedEncoderModel(
        config.WHISPER_MODEL,
        device=config.WHISPER_DEVICE,
        compute_type=config.WHISPER_COMPUTE_TYPE,
        cpu_threads=config.WHISPER_THREADS,
    )


def load_model():
    global _model
    with _lock:
        if _model is None:
            _model = _create_model()
    return _model


def is_ready() -> bool:
    return config.FAKE_ASR or _model is not None


def decode(data: bytes):
    """Decode to 16 kHz mono float32, stopping early if the clip is too long."""
    import av
    import numpy as np

    if not data:
        raise AudioError("The audio clip is empty.")
    if len(data) > config.MAX_AUDIO_BYTES:
        raise AudioError("The audio clip is too large. The limit is 10 MB.")

    limit = int(config.MAX_AUDIO_SECONDS * config.SAMPLE_RATE)
    chunks, total = [], 0
    try:
        with av.open(io.BytesIO(data), mode="r") as container:
            resampler = av.AudioResampler(format="s16", layout="mono", rate=config.SAMPLE_RATE)
            stream = container.streams.audio[0]

            def frames():
                for frame in container.decode(stream):
                    yield from resampler.resample(frame)
                yield from resampler.resample(None)

            for frame in frames():
                chunk = frame.to_ndarray().reshape(-1)
                chunks.append(chunk)
                total += chunk.size
                if total > limit:
                    break
    except (av.FFmpegError, IndexError, ValueError) as error:
        raise AudioError("This file could not be read as audio.") from error

    if total > limit:
        raise AudioError("The audio clip is too long. The limit is 30 seconds.")
    if not total:
        raise AudioError("The audio clip is empty.")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def _transcribe_once(model, audio, temperature: float, is_base: bool) -> Hypothesis:
    segments, _ = model.transcribe(
        audio,
        language="en",
        temperature=temperature,  # a single value, so there is no fallback
        beam_size=5 if is_base else 1,
        best_of=1,
        condition_on_previous_text=False,
        word_timestamps=is_base,
        # Whisper would silently drop unclear speech here. We do our own check.
        no_speech_threshold=None,
    )
    words, no_speech = [], []
    for segment in segments:
        no_speech.append(segment.no_speech_prob)
        if is_base:
            words += [Word(w.word.strip(), w.probability) for w in segment.words or []]
        else:
            words += [Word(w) for w in segment.text.split()]
    # The clip counts as silent only if every part of it does.
    return Hypothesis(words, temperature, min(no_speech, default=1.0))


def transcribe(audio) -> list[Hypothesis]:
    """Transcribe decoded audio once per temperature. Blocks the caller."""
    import ctranslate2

    model = load_model()
    with _lock:
        ctranslate2.set_random_seed(config.RANDOM_SEED)
        try:
            return [
                _transcribe_once(model, audio, temperature, is_base=i == 0)
                for i, temperature in enumerate(config.TEMPERATURES)
            ]
        finally:
            model.encoded = {}  # keep nothing about the clip afterwards


def fake_transcribe(filename: str = "") -> list[Hypothesis]:
    """Fixture transcriptions, chosen by file name ("negation.wav")."""
    path = Path(__file__).parent.parent / "tests" / "fixtures" / "hypotheses.json"
    fixtures = json.loads(path.read_text(encoding="utf-8"))
    data = fixtures.get(Path(filename).stem, fixtures["medicine"])
    return [
        Hypothesis(
            [Word(w, None if i else data["base_prob"]) for w in text.split()],
            config.TEMPERATURES[i],
            data["no_speech_prob"],
        )
        for i, text in enumerate(data["texts"])
    ]


def _report(path: str) -> None:
    audio = decode(Path(path).read_bytes())
    start = time.perf_counter()
    hypotheses = transcribe(audio)
    elapsed = time.perf_counter() - start
    print(f"\n=== {path}  ({audio.size / config.SAMPLE_RATE:.1f} s clip, {elapsed:.1f} s to process)")
    for h in hypotheses:
        print(f"  t={h.temperature:.1f}  {h.text}")
    base = hypotheses[0]
    print("  base probabilities: " + " ".join(f"{w.text}({w.prob:.2f})" for w in base.words))
    print(f"  no_speech_prob: {base.no_speech_prob:.2f}")
    result = find_consensus(hypotheses)
    print(f"  status: {result.status}" + (f" ({result.reason})" if result.reason else ""))
    for s in result.segments:
        if s.type == "locked":
            print("    locked:    " + " ".join(s.words))
        else:
            heard = " / ".join(f"{o.text or '(no word)'} x{o.votes}" for o in s.options)
            print("    uncertain: " + heard)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: python -m app.asr clip.wav [more.wav ...]")
    load_model()
    for clip in sys.argv[1:]:
        try:
            _report(clip)
        except (AudioError, OSError) as error:
            print(f"\n=== {clip}\n  error: {error}")
