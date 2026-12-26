"""Environment settings and thresholds.

Thresholds were chosen on the "tune" clips with `eval/run_eval.py --tune`. Change
them only using evaluation results.
"""

import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # the core logic must run without any extra packages
    pass

# Speech recognition
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small.en")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
WHISPER_THREADS = int(os.getenv("WHISPER_THREADS", "0"))  # 0 lets the library choose
FAKE_ASR = os.getenv("MEANT_FAKE_ASR", "0") == "1"

TEMPERATURES = (0.0, 0.2, 0.4, 0.6, 0.8)  # the first pass is the base pass
RANDOM_SEED = 7
SAMPLE_RATE = 16000
MAX_AUDIO_BYTES = 10 * 1024 * 1024
# The browser stops at 29 s. The margin here allows for encoder padding.
MAX_AUDIO_SECONDS = 30.5

# Consensus
NO_SPEECH_THRESHOLD = 0.8
SUPPORT_THRESHOLD = 1.0  # share of passes that must agree on a word
EMPTY_SUPPORT = 0.8  # share that must hear nothing before an extra word is dropped
MIN_BASE_PROB = 0.7
MAX_UNCERTAIN_SEGMENTS = 2  # so a person is asked two questions at most
MAX_UNCERTAIN_SHARE = 0.6
SHORT_UTTERANCE_WORDS = 2
MAX_ATTACHED_SLOTS = 2  # extra words shown as part of a neighbouring gap

# Suggestions
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_SECONDS = 4.0  # in total, including the retry
GEMINI_TEMPERATURE = 0.0
MIN_SIMILARITY = 0.35
MAX_SUGGESTIONS = 3
MAX_OPTION_WORDS = 5
SHOWN_OPTIONS = 2  # the rest are behind "Something else"
MAX_SENTENCES = 2
MAX_SENTENCE_WORDS = 60
MAX_CONTEXT_CHARS = 200
MAX_PHRASES = 50
MAX_PHRASE_CHARS = 100
MAX_CORRECTIONS = 20
MAX_NOTE_CHARS = 2000
MAX_BOOK_ITEMS = 20
