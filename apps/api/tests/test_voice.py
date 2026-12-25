"""Spoken messages. The speech models are scripted; the formats are Groq's and Gemini's."""

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from twiggy.agent.models import model_chain
from twiggy.agent.voice import SPELLING, in_latin
from twiggy.config import Config
from twiggy.http.app import create_app

from .conftest import start_server

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 300_000  # more than other requests may send


class Speech:
    def __init__(self):
        self.app, self.whisper, self.gemini, self.asked = FastAPI(), [], None, []
        self.app.post("/audio/transcriptions")(self._whisper)
        self.app.post("/chat/completions")(self._gemini)

    async def _whisper(self, request: Request):
        body = await request.body()
        self.asked.append(("whisper", b'name="language"' in body))
        answer = self.whisper.pop(0)
        if answer is None:
            return JSONResponse({"error": {"message": "Rate limit reached"}}, 429)
        # One piece, or a list of them: the words, how likely it is that nobody spoke, how sure of the words, how repetitive.
        pieces = [(*p, *(-0.2, 1)[len(p) - 2:]) for p in (answer if isinstance(answer, list) else [answer])]
        return {"text": " ".join(p[0] for p in pieces), "language": "hindi", "duration": 2.0, "segments": [{
            "id": i, "seek": 0, "start": 0, "end": 2, "text": text, "tokens": [], "temperature": 0, "avg_logprob": sure, "compression_ratio": repeats, "no_speech_prob": silence,
        } for i, (text, silence, sure, repeats) in enumerate(pieces)]}

    async def _gemini(self, request: Request):
        body = await request.json()
        self.asked.append(("gemini", body["messages"][0]["content"][1]["input_audio"]["format"]))
        if self.gemini is None:
            return JSONResponse({"error": {"message": "overloaded"}}, 503)
        message = {"role": "assistant", "content": self.gemini}
        return {"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}


@pytest.fixture
def spoken(ctx, web_user):
    speech = Speech()
    models, url = start_server(speech.app)
    app = create_app(ctx=ctx)
    server, api = start_server(app)
    app.state.models = model_chain(Config(groq_api_key="g", google_generative_ai_api_key="k", groq_base_url=url, gemini_base_url=url))
    u = web_user()
    u.base_url = api

    def say(*whisper, gemini=None, status=200, audio=WAV):
        speech.whisper, speech.gemini, speech.asked = list(whisper), gemini, []
        r = u.post("/api/voice", content=audio, headers={"content-type": "audio/wav"})
        assert r.status_code == status, r.text
        return r.json().get("text", r.json().get("message"))

    say.speech, say.user, say.app = speech, u, app
    yield say
    server.should_exit = models.should_exit = True


def test_words_come_back(spoken):
    assert spoken.user.call("GET", "/api/voice") == {"ready": True}
    assert spoken((" Ek paneer butter masala, order karo.", 0.01)) == "Ek paneer butter masala, order karo."
    assert spoken.speech.asked == [("whisper", False)]


def test_hindi_letters_become_words_genie_knows(spoken):
    assert spoken(("हाँ, ऑर्डर कर दो।", 0.01)) == "haan, order kar do."
    assert in_latin("एक पनीर बैंगन") == "ek paneer बैंगन"
    assert spoken(("ہاں آرڈر کر دو", 0.01), ("हाँ ऑर्डर कर दो", 0.01)) == "haan order kar do"
    assert spoken.speech.asked == [("whisper", False), ("whisper", True)]


def test_silence_is_not_a_message(spoken):
    assert spoken(("Thank you.", 0.9)) == ""
    assert spoken((SPELLING[:80], 0.1)) == ""  # Whisper repeating its hint
    assert spoken(None, gemini="-") == ""
    assert "haan" not in SPELLING.lower() and "order" not in SPELLING.lower()


@pytest.mark.parametrize("made_up", ["Thank you for watching.", "Thanks for watching!", "Thank you so much for watching, bye.", "Please subscribe to my channel.", "Subtitles by the Amara.org community", "See you in the next video."])
def test_words_nobody_said_are_no_message(spoken, made_up):
    """Whisper hears the end of a video in noise, and is sure of it."""
    assert spoken((made_up, 0.01)) == ""
    assert spoken([("Masala dosa, please.", 0.01), (made_up, 0.02)]) == "Masala dosa, please."
    assert spoken(None, gemini=made_up) == ""


def test_what_was_not_clear_is_not_guessed(spoken):
    assert spoken(("I said nice order.", 0.1, -1.3)) == ""
    assert spoken(("dosa dosa dosa dosa dosa dosa dosa", 0.1, -0.3, 3.1)) == ""
    # The unclear piece may have been "but no peanuts", so the rest isn't sent without it.
    assert spoken([("Order bhel puri", 0.01), ("button knee nuts", 0.1, -1.2)]) == ""
    assert spoken(("Thank you.", 0.3)) == "" and spoken(("Thank you.", 0.01)) == "Thank you."
    assert spoken(("Yes.", 0.01)) == "Yes."


def test_gemini_listens_when_groq_cannot(spoken):
    assert spoken(None, gemini="masala dosa") == "masala dosa"
    assert spoken.speech.asked == [("whisper", False), ("gemini", "wav")]
    assert "Gemini is overloaded" in spoken(None, status=503)


def test_only_recordings_from_the_website(spoken, eval_user):
    assert "WAV" in spoken(audio=b"hello", status=400)
    assert "too long" in spoken(audio=WAV + b"\x00" * 5_000_000, status=400)
    assert eval_user().post("/api/voice", content=WAV).status_code == 403
    spoken.app.state.models = []
    assert spoken.user.call("GET", "/api/voice") == {"ready": False}


def test_other_requests_stay_small(web_user):
    assert web_user().post("/api/chat", content=WAV).status_code == 413
