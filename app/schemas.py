"""Shapes of the API responses and of the replies expected from Gemini."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app import config


class Option(BaseModel):
    text: str  # "" means that no word was said here
    source: Literal["heard", "suggested"]
    votes: int = 0


class LockedSegment(BaseModel):
    id: str
    type: Literal["locked"] = "locked"
    words: list[str]


class UncertainSegment(BaseModel):
    id: str
    type: Literal["uncertain"] = "uncertain"
    options: list[Option]
    shown: int  # show this many at first, and the rest under "Something else"


Segment = Annotated[LockedSegment | UncertainSegment, Field(discriminator="type")]


class Timing(BaseModel):
    asr: int = 0
    consensus: int = 0
    suggest: int = 0


class InterpretResponse(BaseModel):
    status: Literal["ready", "choose", "repeat"]
    reason: Literal["no_speech", "too_unclear"] | None = None
    segments: list[Segment] = []
    hypotheses: list[str] = []
    suggestions_available: bool = False
    timing_ms: Timing = Timing()


class SentencesRequest(BaseModel):
    sentence: str = Field(max_length=1000)  # as it stands on the screen
    hypotheses: list[Annotated[str, Field(max_length=2000)]] = Field(min_length=1, max_length=10)
    phrasebook: list[str] = []
    context: str = ""


class SentenceOption(BaseModel):
    text: str
    # True if a negation or number differs from the sentence on the screen.
    changes_critical: bool


class SentencesResponse(BaseModel):
    sentences: list[SentenceOption] = []
    suggestions_available: bool = False


class HealthResponse(BaseModel):
    ok: bool = True
    asr_ready: bool
    gemini_configured: bool


# Replies expected from Gemini


class GapOptions(BaseModel):
    id: str
    options: list[str] = Field(description=f"Best first, at most {config.MAX_SUGGESTIONS}")


class SuggestReply(BaseModel):
    gaps: list[GapOptions]


class SentencesReply(BaseModel):
    sentences: list[str]
