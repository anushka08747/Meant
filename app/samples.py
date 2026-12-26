"""A few TORGO clips to try. They are listed only if the dataset is present.

The audio is not part of this project and must not be published with it.
See eval/README.md for how to get it. The clips were picked to show clear
speech, words in doubt and cases that Meant cannot solve.
"""

from pathlib import Path

from app.schemas import Sample

CLIPS = Path(__file__).parent.parent / "data" / "torgo" / "clips"
NAMES = (
    "F04/Session2_0109",
    "M05/Session2_0387",
    "F03/Session2_0055",
    "F01/Session1_0106",
    "M01/Session2_3_0275",
    "F03/Session1_0055",
    "M03/Session2_0391",
    "F01/Session1_0093",
)


def path_of(sample_id: int) -> Path | None:
    if not 0 <= sample_id < len(NAMES):
        return None
    path = CLIPS / f"{NAMES[sample_id]}.wav"
    return path if path.is_file() else None


def available() -> list[Sample]:
    found = []
    for i, name in enumerate(NAMES):
        prompt = CLIPS / f"{name}.txt"
        if path_of(i) and prompt.is_file():
            text = " ".join(prompt.read_text(encoding="utf-8", errors="replace").split())
            found.append(Sample(id=i, speaker=name.split("/")[0], text=text))
    return found
