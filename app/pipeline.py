"""Join speech recognition, consensus and suggestions."""

import asyncio
import time

from app import asr, config, schemas
from app.consensus import Hypothesis, find_consensus
from app.suggest import suggest_gaps


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


def _recognize(data: bytes, filename: str) -> list[Hypothesis]:
    if config.FAKE_ASR:
        return asr.fake_transcribe(filename)
    return asr.transcribe(asr.decode(data))


async def interpret(
    data: bytes,
    filename: str,
    phrasebook: list[str],
    context: str,
    corrections: list[schemas.Correction],
) -> schemas.InterpretResponse:
    timing = schemas.Timing()

    start = time.perf_counter()
    hypotheses = await asyncio.to_thread(_recognize, data, filename)
    timing.asr = _ms(start)

    start = time.perf_counter()
    result = find_consensus(hypotheses)
    timing.consensus = _ms(start)

    options, available = {}, bool(config.GEMINI_API_KEY)
    if result.status == "choose":  # otherwise there is nothing to suggest
        start = time.perf_counter()
        options, available = await suggest_gaps(
            result.segments, phrasebook, context, corrections
        )
        timing.suggest = _ms(start)

    segments = []
    for s in result.segments:
        if s.type == "locked":
            segments.append(schemas.LockedSegment(id=s.id, words=s.words))
            continue
        choices, shown = options[s.id]
        segments.append(
            schemas.UncertainSegment(
                id=s.id,
                options=[schemas.Option(text=o.text, source=o.source, votes=o.votes) for o in choices],
                shown=shown,
            )
        )
    return schemas.InterpretResponse(
        status=result.status,
        reason=result.reason,
        segments=segments,
        hypotheses=[h.text for h in hypotheses],
        suggestions_available=available,
        timing_ms=timing,
    )
