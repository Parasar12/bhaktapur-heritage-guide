"""Run from the project folder with: python -m pytest. No API key needed."""
import io
import json
import wave
from types import SimpleNamespace

import numpy as np
from google import genai

import voice


def recording(loudness, seconds=1):
    """A WAV file like the one the microphone button makes."""
    wave_shape = np.sin(np.arange(16000 * seconds) * 0.1) * loudness * 32767
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(16000)
        sound.writeframes(wave_shape.astype(np.int16).tobytes())
    return file.getvalue()


class FakeClient:
    """Stands in for Gemini. Each model gives one reply, where an Exception means it is unavailable."""

    def __init__(self, replies):
        self.models = self
        self.replies = replies
        self.contents = None

    def generate_content(self, model, contents, config):
        self.contents = contents
        reply = self.replies[model]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, bytes):
            part = SimpleNamespace(inline_data=SimpleNamespace(data=reply))
            return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])
        return SimpleNamespace(text=reply)


def translate(*replies, **what):
    client = FakeClient({str(i): reply for i, reply in enumerate(replies)})
    return voice.translate(client, list(client.replies), "Nepali", **what), client.contents


GOOD = json.dumps({"heard": "How much?", "translation": "कति हो?", "pronunciation": "Kati ho?"})


def test_silence_is_noticed_before_asking_the_ai():
    assert voice.is_silent(recording(0)) and voice.is_silent(recording(0.005))
    assert not voice.is_silent(recording(0.05))
    assert not voice.is_silent(b"not a wav file")


def test_a_recording_is_sent_with_the_language_of_the_speaker():
    sound = recording(0.5)
    result, contents = translate(GOOD, recording=sound, spoken_language="French")
    assert result == json.loads(GOOD)
    assert "French" in contents[0] and contents[1].inline_data.data == sound


def test_typed_text_is_sent_as_text():
    result, contents = translate(GOOD, text="How much?")
    assert result["translation"] == "कति हो?"
    assert contents.endswith("TEXT: How much?") and "recording" not in contents


def test_the_next_model_is_asked_after_a_failure_or_a_bad_reply():
    for bad in (RuntimeError("busy"), "not json", "[]", "{}"):
        assert translate(bad, GOOD, text="Hi")[0]["translation"] == "कति हो?"
    assert translate(RuntimeError("busy"), text="Hi")[0] is None


def test_no_speech_gives_no_invented_translation():
    reply = json.dumps({"heard": "", "translation": "नमस्ते", "pronunciation": None})
    assert translate(reply, recording=recording(0.5))[0] == {"heard": "", "translation": "", "pronunciation": ""}


def test_reading_aloud_falls_back_to_the_next_voice():
    assert voice.read_aloud(FakeClient({"a": RuntimeError("limit"), "b": b"sound"}), "Hi", ["a", "b"]) == b"sound"
    assert voice.read_aloud(FakeClient({"a": RuntimeError("limit")}), "Hi", ["a"]) is None


def test_the_voice_is_asked_for_on_the_version_of_the_api_that_has_it(monkeypatch):
    asked = []
    client = genai.Client(api_key="none")
    monkeypatch.setattr(client._api_client, "_request", lambda request, *rest, **more: asked.append(request.url) or 1 / 0)
    assert voice.read_aloud(client, "Hi", ["a"]) is None
    assert len(asked) == 1 and "/v1beta/models/a:generateContent" in asked[0]


def test_a_failure_is_written_to_the_log(caplog):
    voice.read_aloud(FakeClient({"a": RuntimeError("daily limit")}), "Hi", ["a"])
    assert "daily limit" in caplog.text


def test_numbers_and_prices_are_said_in_nepali():
    assert voice.nepali_to_say("रु. 500") == "रुपैयाँ  ५००"


def test_nepali_is_read_by_the_voice_on_the_server(monkeypatch):
    class FakePiper:
        def synthesize_wav(self, text, sound):
            sound.setnchannels(1)
            sound.setsampwidth(2)
            sound.setframerate(22050)
            sound.writeframes(text.encode())

    monkeypatch.setattr(voice, "nepali_voice", FakePiper())
    assert voice.read_nepali_aloud("नमस्ते").startswith(b"RIFF")


def test_a_damaged_download_of_the_voice_is_never_used(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(voice, "nepali_voice", None)
    monkeypatch.setattr(voice.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(voice.urllib.request, "urlopen", lambda *rest, **more: io.BytesIO(b"something else"))
    assert voice.read_nepali_aloud("नमस्ते") is None
    assert not list(tmp_path.iterdir()) and "not the expected file" in caplog.text
