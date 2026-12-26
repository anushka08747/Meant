<div align="center">
  <img src="static/icon.svg" alt="Meant logo" width="96">

  <h1>Meant</h1>

  <h3>Say it your way. We'll ask about the word we missed.</h3>

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?style=flat&logo=fastapi&logoColor=white)
![Whisper](https://img.shields.io/badge/Whisper-small.en-black?style=flat&logo=openai)
![Gemini](https://img.shields.io/badge/Gemini-3.5_Flash_Lite-8E75B2?style=flat&logo=googlegemini&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=flat)

  <img src="docs/home.png" alt="The Meant homepage. It shows one sentence heard five times, with one word that keeps changing." width="820">
</div>

---

## Overview

Meant is a communication aid for people whose speech is hard to understand (dysarthria), for example after a stroke or with Parkinson's, ALS or cerebral palsy. You speak, Meant works out which words it is sure of, asks you about the ones it is not, and says the finished sentence out loud when you tap it.

## Hackathon Submission

This project was built for Genhacks, in the Healthcare & Environmental track.

**Key Innovation:** Meant listens to the same recording five times and uses the disagreement between the results to find the words it should ask about. Most voice AI guesses what you meant. Ours asks about the one word it didn't catch.

**Measured on real speech:** On clips where Meant gave a sentence, 2.5% of the words it kept without asking were wrong, compared with 11.5% of the words from Whisper alone. It also asked for a repeat on 54% of clips. The [full results](#evaluation) include the parts where it did worse.

## The Problem

Speech recognition makes many more mistakes on dysarthric speech, and it does not tell you which words it got wrong. Adding a language model often makes the sentence read better without making it right. When the sentence is about medicine or pain, a confident wrong guess is worse than a question.

## Solution

**Five Listens**: One recording is transcribed five times with different settings. Words that stay the same are locked. Words that keep changing become a question.

**One Small Question**: You see two words to pick from, and at most two questions per sentence. "Something else" shows the rest, or lets you type your own.

**Careful With "Not" and Numbers**: If one listen hears "want" and another hears "not want", or "two" and "ten", you always see both.

**Asks You to Repeat**: If too much is unclear, Meant says so and does not guess.

**You Have the Last Word**: Every word can be changed, and nothing is spoken until you tap the sentence.

**Your Words**: A phrasebook, a place and your earlier corrections help it suggest words that fit you.

### A Worked Example

A person says something that sounds like "I nee my medsin fom the kishen". Meant hears:

| Listen | Result |
|---|---|
| 1 | I need my **medicine** from the kitchen |
| 2 | I need my **medicine** from the kitchen |
| 3 | I need my **machine** from the kitchen |
| 4 | I need my **medicine** from the kitchen |
| 5 | I need my **madison** from the kitchen |

Six words agree, so they are locked. One does not, so Meant asks: "medicine" or "machine"? One tap picks the word, and another speaks the sentence.

<div align="center">
  <img src="docs/record.png" alt="The recording screen, with one large microphone button" width="250">
  <img src="docs/question.png" alt="The question screen, asking whether the word was medicine or machine" width="250">
  <img src="docs/check.png" alt="The check screen, with the full sentence to tap and speak" width="250">
  <p><em>The app running this example. The five transcriptions here are sample data, not a recording of a patient.</em></p>
</div>

---

## Installation

### Prerequisites

- Python 3.11 or higher
- Chrome or Edge, and a microphone
- About 1 GB of free disk space
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) (optional)

You do not need a graphics card, Node.js or ffmpeg.

### Setup Instructions

**1. Clone Repository**

```bash
git clone https://github.com/anushka08747/Meant.git
cd Meant
```

**2. Install Dependencies**

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**3. Configure Environment Variables**

```bash
cp .env.example .env  # Windows Command Prompt: copy .env.example .env
```

Open `.env` and add your key:

```env
GEMINI_API_KEY=your_gemini_api_key
```

Without a key, Meant still works. It offers only the words it heard, and does not suggest others.

**4. Start Meant**

```bash
uvicorn app.main:app --port 8420
```

Open [http://localhost:8420](http://localhost:8420).

The first start downloads the Whisper model (about 500 MB), so give it a few minutes. Later starts are quick. Browsers allow the microphone only on `localhost` or over HTTPS.

### Settings

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | empty | Turns on suggestions |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model used for suggestions |
| `WHISPER_MODEL` | `small.en` | Use `base.en` on a slower computer. The results below are for `small.en` |
| `WHISPER_DEVICE` | `cpu` | Set to `cuda` for an NVIDIA graphics card |
| `WHISPER_COMPUTE_TYPE` | `int8` | Number format used by Whisper |
| `MEANT_FAKE_ASR` | `0` | Set to `1` to use sample transcriptions with no model |

---

## System Architecture

```mermaid
flowchart TD
    A["Browser: record or choose a file"] -->|audio| B["FastAPI server"]
    B --> C["Whisper, five passes<br/>same clip, different temperatures"]
    C --> D["Consensus<br/>align the results and compare each word"]
    D -->|"all agree"| E["Locked words"]
    D -->|"disagree"| F["Words in doubt"]
    D -->|"too much in doubt"| G["Ask the person to repeat"]
    F -->|"text only"| H["Gemini: suggest words for the gaps"]
    H --> I["Checks in code<br/>similar sound, same negations and numbers"]
    I --> J["The person picks a word"]
    E --> K["The person checks the sentence"]
    J --> K
    K -->|"tap"| L["Browser speaks it"]
```

### How a Word Gets Locked

The five transcriptions are lined up word by word, in the style of ROVER voting. A word is locked only if all five agree and Whisper gave it a probability of at least 0.7. An extra word heard by just one listen is dropped, unless it is a negation, a number or part of the first and most careful listen. If more than two places or more than 60% of the words are in doubt, Meant asks for a repeat.

### What Gemini Can and Cannot Do

Gemini gets the sentence with gaps in it, and its answers are matched to those gaps by id. It has no way to change a locked word, because that is how the code is built and not just what the prompt asks for. A suggestion is thrown away if it does not sound like something that was heard, or if it adds or removes a negation or a number.

"Show other sentences" asks Gemini for whole sentences, which can differ in any word. It runs only when you ask, and a sentence is used only if you pick it. If Gemini is slow or offline, the app carries on after four seconds with the words it heard.

## User Flow

1. **Get Started**: Pick colours, a voice and a few phrases
2. **Speak**: Tap the circle once to start and once to stop
3. **Answer**: Pick the word you said, if Meant asks
4. **Check**: Read the sentence and change any word
5. **Tap to Speak**: Your chosen voice says it out loud

---

## Evaluation

We ran Meant on 87 recordings from 5 speakers with dysarthria in the TORGO dataset. The settings were chosen on three other speakers and committed before this run. No person took part, so the taps are simulated.

**Safety.** On the 40 clips where Meant gave a sentence:

| Measure | Result |
|---|---|
| Words Meant locked that were wrong | **2.5%** (6 of 238) |
| Words from Whisper alone that were wrong | 11.5% (34 of 296) |
| Questions per clip | 0.85 |

**Word error rate.** On the same 40 clips from 5 speakers, lower is better:

| System | Word error rate |
|---|---|
| Whisper alone | 13.3% |
| Whisper, rewritten freely by Gemini | 15.0% |
| Meant, always taking the first option | 13.7% |
| Meant, best option taken (upper limit) | 10.2% |

The last row is the most a person could reach by tapping. It is not a measure of how well people do.

**Where it did worse:**

- Meant asked for a repeat on 54% of clips (47 of 87). Whisper got 73.5% of the words wrong on those clips.
- Always taking the first option is slightly worse than using Whisper alone. The gain comes from asking the person.
- Results depend heavily on the speaker. The clearest speaker had no repeats in 20 clips, and the hardest had 19 in 20. That clearest speaker also accounts for 134 of the 238 locked words.

The median time was 3.8 seconds per clip on a laptop CPU. With this few speakers, treat the numbers as a guide. The full tables are in [eval/results.md](eval/results.md), and [eval/README.md](eval/README.md) explains how to run it again.

---

## Privacy

- Audio is turned into text on the computer running the Meant server. It is kept in memory and is not saved.
- With a Gemini key set, text goes to Google Gemini. This includes the words heard, your phrasebook, your place, your corrections and any note you ask it to sort.
- Your phrasebook, corrections and settings are stored in your browser. "Clear saved data" removes them.
- Meant uses voices on your device by default. If you turn on online voices, the sentence goes to the company that provides the voice.

## Limits

- **Not a medical device.** Meant has not been tested with patients or clinicians. Do not rely on it in an emergency.
- **It can be wrong without knowing.** If all five listens make the same mistake, the word is locked. In one clip we tried during development, all five heard "notch" as "not". Always read the sentence before you tap it.
- **It suits milder dysarthria.** With severe dysarthria, it will mostly ask for a repeat.
- **English only.**
- **Read speech only.** The evaluation used people reading prompts aloud. Everyday speech may give different results.

---

## Development

### Tests

```bash
pytest
```

The browser tests are skipped unless Playwright is installed:

```bash
pip install playwright
playwright install chromium
```

To see the five listens for any audio file:

```bash
python -m app.asr clip.wav
```

### Project Structure

```
Meant/
├── app/                  # Python backend
│   ├── asr.py            # Five Whisper passes
│   ├── consensus.py      # Lines up the passes and finds words in doubt
│   ├── normalize.py      # Word clean-up, negations and numbers
│   ├── suggest.py        # Gemini requests and the checks on its answers
│   ├── pipeline.py       # Joins the steps together
│   ├── main.py           # API and web server
│   ├── samples.py        # Clips for the "Hear real clips" page
│   ├── schemas.py        # Request and response shapes
│   └── config.py         # Settings and thresholds
├── static/               # Homepage and app, in plain HTML, CSS and JavaScript
├── eval/                 # Evaluation script and results
├── tests/                # Unit, API and browser tests
└── docs/                 # Screenshots
```

### API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Shows whether Whisper and Gemini are ready |
| `POST /api/interpret` | Takes a clip, and returns locked words and questions |
| `POST /api/sentences` | Suggests other sentences, on request |
| `POST /api/book` | Sorts a note into people, places and phrases |
| `GET /api/samples` | Lists the TORGO clips, if they are on this computer |

### Real Clips

The "Hear real clips" page needs the TORGO dataset, which we cannot share here. Follow [eval/README.md](eval/README.md) to get it from its authors.

---

## Prior Work

Meant builds on known ideas. Speech aids for dysarthria already exist, and so does research on correcting speech recognition with language models. Combining several transcriptions by voting comes from ROVER. Our contribution is to use the disagreement to decide when to ask the person, and to measure how often the words we did not ask about were wrong.

- J. G. Fiscus (1997). A post-processing system to yield reduced word error rates: Recognizer Output Voting Error Reduction (ROVER).
- A. Radford et al. (2022). Robust Speech Recognition via Large-Scale Weak Supervision.
- F. Rudzicz, A. K. Namasivayam and T. Wolff (2012). The TORGO database of acoustic and articulatory speech from speakers with dysarthria. Language Resources and Evaluation 46(4).

## License

MIT License. See [LICENSE](LICENSE). The fonts in `static/fonts` have their own open licences, included beside them. The TORGO dataset is not part of this repository and has its own terms.

---

## Acknowledgments

Built with:

- [Whisper](https://github.com/openai/whisper) `small.en` - Speech recognition model
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2) and [PyAV](https://github.com/PyAV-Org/PyAV) - Running Whisper and reading audio
- [Google Gemini](https://ai.google.dev) `gemini-3.5-flash-lite` through [google-genai](https://github.com/googleapis/python-genai) - Word and sentence suggestions
- [FastAPI](https://fastapi.tiangolo.com), [Uvicorn](https://www.uvicorn.org), [Pydantic](https://docs.pydantic.dev), python-multipart and python-dotenv - Web server
- [NumPy](https://numpy.org) - Audio data
- Web Speech API and MediaRecorder - Speaking and recording in the browser
- [DM Sans](https://fonts.google.com/specimen/DM+Sans) and [Noto Sans](https://fonts.google.com/noto/specimen/Noto+Sans) - Fonts
- [pytest](https://pytest.org), [HTTPX](https://www.python-httpx.org) and [Playwright](https://playwright.dev) - Testing
- [TORGO](https://www.cs.toronto.edu/~complingweb/data/TORGO/torgo.html) - Evaluation recordings
- [Claude Code](https://claude.com/claude-code) by Anthropic - AI coding tool, used to write the code, tests and documentation

The look and screen flow of the app follow Second Voice, and the homepage layout follows Gatecheck. We did not use code from either project.
