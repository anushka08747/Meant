import io
import wave

import pytest

from app import asr, config

pytest.importorskip("av")
np = pytest.importorskip("numpy")


def wav(seconds, rate=16000, channels=1):
    samples = np.zeros(int(seconds * rate) * channels, dtype=np.int16)
    samples[::50] = 8000
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(samples.tobytes())
    return buffer.getvalue()


@pytest.mark.parametrize("rate, channels", [(16000, 1), (48000, 2), (44100, 1)])
def test_decode_gives_16k_mono_float(rate, channels):
    audio = asr.decode(wav(2, rate, channels))
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert audio.size == pytest.approx(2 * config.SAMPLE_RATE, abs=50)
    assert 0 < abs(audio).max() <= 1


def test_full_length_recording_is_accepted():
    assert asr.decode(wav(30.2)).size > 30 * config.SAMPLE_RATE


@pytest.mark.parametrize(
    "data, message",
    [
        (b"", "empty"),
        (b"this is not audio" * 100, "could not be read"),
        (b"0" * (config.MAX_AUDIO_BYTES + 1), "too large"),
        (wav(31), "too long"),
        (wav(0), "empty|could not be read"),
    ],
)
def test_bad_audio_is_rejected(data, message):
    with pytest.raises(asr.AudioError, match=message):
        asr.decode(data)


def test_fake_mode_picks_a_fixture_by_file_name():
    assert "pills" in asr.fake_transcribe("negation.wav")[0].text
    assert "medicine" in asr.fake_transcribe("recording.webm")[0].text
