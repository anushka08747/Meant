import pytest

from app import config, suggest


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """Tests never use the real key or the network."""

    async def blocked(*_):
        raise AssertionError("Gemini was called without a mock")

    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(suggest, "_generate", blocked)


@pytest.fixture
def gemini(monkeypatch):
    """Set the replies. Returns the list of payloads that were sent."""
    sent = []

    def use(*replies):
        queue = list(replies)

        async def fake(system, payload, schema):
            sent.append(payload)
            reply = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(reply, Exception):
                raise reply
            if callable(reply):
                return await reply()
            return reply

        monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
        monkeypatch.setattr(suggest, "_generate", fake)
        return sent

    return use
