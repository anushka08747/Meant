# Evaluation results

Written by `python -m eval.run_eval`. Do not edit by hand.

- Run on 2026-12-26: 87 clips, 5 speakers from the TORGO dataset of dysarthric speech.
- Speech recognition: Whisper `small.en`, 5 passes, CPU int8. Suggestions: `gemini-3.5-flash-lite`.
- No phrasebook, place or learned corrections were used.
- No person took part. The taps are simulated.

## Word error rate

Lower is better. A clip counts as kept if Meant did not ask for a repeat.

| System | Kept clips (40 clips, 5 speakers) | All clips (87 clips, 5 speakers) |
|---|---|---|
| A. Whisper only | 13.3% (39 of 293) | 47.3% (319 of 674) |
| B. Whisper, rewritten by Gemini | 15.0% (44 of 293) | 47.9% (323 of 674) |
| C. Meant, always the first option | 13.7% (40 of 293) | not applicable |
| D. Meant, best option (upper limit) | 10.2% (30 of 293) | not applicable |
| D, only the options shown at first (upper limit) | 11.3% (33 of 293) | not applicable |

D picks the option closest to the true sentence. It is the most a person could reach
by tapping, **not** a measure of how well people do. It leaves out typing a word,
changing a word and asking for other sentences.

## Safety

All on the kept clips (40 clips, 5 speakers) unless stated.

| Measure | Result |
|---|---|
| **Locked words that were wrong** | **2.5% (6 of 238)** |
| For comparison, words from Whisper only that were wrong | 11.5% (34 of 296) |
| Locked negations and numbers that were wrong | 0.0% (0 of 7) |
| Sentences with no question asked that had an error | 5.6% (1 of 18) |
| Questions per clip | 0.85 |
| Clips where Meant asked for a repeat (87 clips, 5 speakers) | 54.0% (47 of 87) |
| Words Whisper got wrong on those clips (47 clips) | 73.5% (280 of 381) |
| Repeats where Whisper alone had every word right | 2.1% (1 of 47) |
| Median processing time (87 clips, 5 speakers) | 3.8 s |

A locked word is one that Meant shows without asking about it. The person can still change
it before the sentence is spoken.

## By speaker

| Speaker | Clips | Repeats | A, kept clips | D, kept clips | Locked words wrong |
|---|---|---|---|---|---|
| F01 | 7 | 6 | 25.0% (2 of 8) | 25.0% (2 of 8) | 0.0% (0 of 5) |
| F04 | 20 | 0 | 4.9% (7 of 142) | 3.5% (5 of 142) | 1.5% (2 of 134) |
| M02 | 20 | 13 | 26.4% (14 of 53) | 20.8% (11 of 53) | 7.9% (3 of 38) |
| M04 | 20 | 19 | 30.0% (3 of 10) | 30.0% (3 of 10) | 0.0% (0 of 5) |
| M05 | 20 | 9 | 16.2% (13 of 80) | 11.2% (9 of 80) | 1.8% (1 of 56) |

## Where Meant did worse

- Meant gave no sentence on 47 of 87 clips. Whisper alone always gives one, right or wrong.
- B, the Gemini rewrite, made more word errors than Whisper alone on the kept clips.
- C, always the first option, made more word errors than Whisper alone on the kept clips.
- B, the Gemini rewrite, made more word errors than Whisper alone on all clips.
- C was worse than Whisper alone on 1 of 40 kept clips.

## Notes

- Thresholds: support 1.0, minimum word probability 0.7, at most 2 questions, at most 60% of words in doubt. They were checked on other speakers (`--tune`).
- Every clip that was looked at during development was left out. Other clips by the same
  speakers were looked at, so these speakers were not completely new.
- Case and punctuation are ignored. Different spellings of a word count as errors.
- The speakers read prompts aloud. Everyday speech may give different results.
- Gemini did not answer in time on 0 of 22 clips with a question, so only heard words were offered. B failed on 0 clips and used the transcript as it was.
- With this few speakers, the numbers are a guide and not a precise measurement.

TORGO: F. Rudzicz, A. K. Namasivayam and T. Wolff (2012), The TORGO database of acoustic and
articulatory speech from speakers with dysarthria, Language Resources and Evaluation 46(4).
