import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from app import asr, config, pipeline
from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "FAKE_ASR", True)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def post(client, name="medicine.wav", data=b"x", **fields):
    return client.post("/api/interpret", files={"audio": (name, data)}, data=fields)


def test_health(client):
    assert client.get("/api/health").json() == {
        "ok": True,
        "asr_ready": True,
        "gemini_configured": False,
    }


def test_choose_without_a_key(client):
    body = post(client).json()
    assert (body["status"], body["reason"], body["suggestions_available"]) == ("choose", None, False)
    assert body["segments"][0] == {"id": "s0", "type": "locked", "words": ["I", "need", "my"]}
    gap = body["segments"][1]
    assert gap["shown"] == 2
    assert gap["options"][0] == {"text": "medicine", "source": "heard", "votes": 3}
    assert len(body["hypotheses"]) == 5
    assert set(body["timing_ms"]) == {"asr", "consensus", "suggest"}


def test_suggestions_never_change_locked_words(client, gemini):
    options = {"gaps": [{"id": "s0", "options": ["You hate my"]}, {"id": "s1", "options": ["medication"]}]}
    sent = gemini(json.dumps(options))
    body = post(client, context="At home", phrasebook='["Call my sister"]').json()
    assert [s["words"] for s in body["segments"] if s["type"] == "locked"] == [
        ["I", "need", "my"],
        ["from", "the", "kitchen."],
    ]
    assert body["segments"][1]["options"][1] == {"text": "medication", "source": "suggested", "votes": 0}
    assert body["suggestions_available"] and sent[0]["context"] == "At home"


@pytest.mark.parametrize(
    "name, status, reason",
    [("all_agree", "ready", None), ("no_speech", "repeat", "no_speech"), ("too_unclear", "repeat", "too_unclear")],
)
def test_gemini_is_not_called_when_nothing_is_in_doubt(client, gemini, name, status, reason):
    sent = gemini("{}")
    body = post(client, f"{name}.wav").json()
    assert (body["status"], body["reason"], sent) == (status, reason, [])


@pytest.mark.parametrize("phrasebook", ["nonsense", "{}", "[1]", '"a"'])
def test_bad_phrasebook(client, phrasebook):
    response = post(client, phrasebook=phrasebook)
    assert response.status_code == 422 and "phrasebook" in response.json()["error"]


def test_missing_audio(client):
    response = client.post("/api/interpret", data={"context": "x"})
    assert response.status_code == 422 and list(response.json()) == ["error"]


def test_unreadable_audio(client, monkeypatch):
    pytest.importorskip("av")
    monkeypatch.setattr(config, "FAKE_ASR", False)
    response = post(client, data=b"not audio" * 50)
    assert (response.status_code, response.json()) == (400, {"error": "This file could not be read as audio."})


def test_oversized_upload(client):
    assert post(client, data=b"0" * (config.MAX_AUDIO_BYTES + 300_000)).status_code == 413


def test_unexpected_error_shows_no_details(client, monkeypatch):
    def broken(*_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(asr, "fake_transcribe", broken)
    response = post(client)
    assert response.status_code == 500 and "secret" not in response.text


def test_other_sentences(client, gemini):
    gemini(json.dumps({"sentences": ["I need my medicine"]}))
    body = {"sentence": "I name my medicine", "hypotheses": ["I name my medicine"]}
    assert client.post("/api/sentences", json=body).json() == {
        "sentences": [{"text": "I need my medicine", "changes_critical": False}],
        "suggestions_available": True,
    }
    assert client.post("/api/sentences", json={"sentence": "x"}).status_code == 422


def test_page_is_served(client):
    assert client.get("/").status_code == 200
