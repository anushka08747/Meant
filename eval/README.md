# Evaluation

`run_eval.py` measures Meant on recordings with known sentences and writes [results.md](results.md).

## What is compared

| System | Meaning |
|---|---|
| A. Whisper only | The first transcription, with no help |
| B. Whisper, rewritten by Gemini | Gemini rewrites that transcription freely |
| C. Meant, first option | The first option is always taken |
| D. Meant, best option | The option closest to the true sentence is taken |

D is an upper limit on what a person could reach by tapping. It does not show how well people do.

The most important number is the share of **locked words that were wrong**. Meant shows these words without asking about them, so a mistake there is easy to miss.

## Get the clips

The results use the [TORGO database](https://www.cs.toronto.edu/~complingweb/data/TORGO/torgo.html). Read its licence first. The audio and prompts are not in this repository and must not be added to it.

1. Download `F.tar.bz2` and `M.tar.bz2` into `data/torgo/`.
2. Run `python -m eval.prepare_torgo data/torgo/F.tar.bz2 data/torgo/M.tar.bz2`.

This writes `eval/manifest.csv` with the clips named in [clips.txt](clips.txt). To use your own recordings, write that file yourself. [manifest.example.csv](manifest.example.csv) shows the format. `context` may be empty, and `split` is `tune` or `report`.

## Run it

```
python -m eval.run_eval --tune     # compare thresholds on the tuning speakers
python -m eval.run_eval            # measure the reporting speakers, needs GEMINI_API_KEY
python -m eval.run_eval --saved    # write results.md again from the last run
```

Transcripts of each clip go to `data/`, which git ignores.

## How the thresholds were chosen

- Speakers F03, M01 and M03 were used for tuning. F01, F04, M02, M04 and M05 were used for reporting.
- The rule was to take the settings with the fewest wrong locked words, as long as Meant asked for a repeat on at most 10 percentage points more clips than before.
- On the 60 tuning clips, wrong locked words went from 10.0% (31 of 309) to 3.7% (9 of 241). Repeats went from 12 to 18 clips.
- The settings were committed before the reporting speakers were measured.

The tuning numbers are better than can be expected on new speakers. Use the numbers in results.md.
