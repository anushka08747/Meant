"""Extract sentence clips from the TORGO archives and list them in a CSV.

Usage: python -m eval.prepare_torgo data/torgo/F.tar.bz2 data/torgo/M.tar.bz2

Only head microphone audio and prompts are kept. The clips stay in data/,
which git ignores. Check the TORGO licence before use. The clips named in
eval/clips.txt are also written to eval/manifest.csv for eval/run_eval.py.
"""

import csv
import re
import sys
import tarfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

OUT = Path("data/torgo/clips")
MEMBER = re.compile(r"(?:^|/)([FM]C?\d\d)/(Session[\w-]*)/(wav_headMic|prompts)/(\d+)\.(wav|txt)$")
MIN_WORDS = 4


def extract(archive: str) -> int:
    count = 0
    # Read as a stream. Output paths are built from the matched parts only.
    with tarfile.open(archive, "r|bz2") as tar:
        for member in tar:
            match = MEMBER.search(member.name)
            if not (match and member.isfile()):
                continue
            speaker, session, _, number, suffix = match.groups()
            target = OUT / speaker / f"{session}_{number}.{suffix}"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(member).read())
            count += 1
    return count


def is_sentence(prompt: str) -> bool:
    """Skip single words, picture prompts, instructions and unusable clips."""
    unusable = any(mark in prompt for mark in "[]/\\") or "xxx" in prompt.lower()
    return not unusable and len(prompt.split()) >= MIN_WORDS


def write_index() -> dict[str, int]:
    counts: dict[str, int] = {}
    with open("data/torgo/sentences.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["path", "reference", "context", "speaker", "split"])
        for prompt_path in sorted(OUT.glob("*/*.txt")):
            wav = prompt_path.with_suffix(".wav")
            prompt = " ".join(prompt_path.read_text(encoding="utf-8", errors="replace").split())
            if wav.exists() and wav.stat().st_size > 16000 and is_sentence(prompt):
                speaker = prompt_path.parent.name
                writer.writerow([wav.as_posix(), prompt, "", speaker, ""])
                counts[speaker] = counts.get(speaker, 0) + 1
    return counts


def write_manifest() -> int:
    """List the evaluation clips, with their prompts and split."""
    lines = Path("eval/clips.txt").read_text(encoding="utf-8").splitlines()
    splits = {name: split for split, name in (x.split() for x in lines if x and x[0] != "#")}
    with open("data/torgo/sentences.csv", newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    count = 0
    with open("eval/manifest.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ["path", "reference", "context", "speaker", "split"])
        writer.writeheader()
        for row in rows:
            name = row["path"].removeprefix(f"{OUT.as_posix()}/").removesuffix(".wav")
            if name in splits:
                writer.writerow(row | {"split": splits[name]})
                count += 1
    return count


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    with ProcessPoolExecutor() as pool:
        for name, n in zip(sys.argv[1:], pool.map(extract, sys.argv[1:])):
            print(f"{name}: {n} files kept")
    print("Sentence clips per speaker:", write_index())
    print("Clips in eval/manifest.csv:", write_manifest())
