"""Environment settings and thresholds.

Thresholds are starting values. Change them only using evaluation results.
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
SUPPORT_THRESHOLD = 0.8
MIN_BASE_PROB = 0.45
MAX_UNCERTAIN_SEGMENTS = 3
MAX_UNCERTAIN_SHARE = 0.5
SHORT_UTTERANCE_WORDS = 2
MAX_ATTACHED_SLOTS = 2  # extra words shown as part of a neighbouring gap
