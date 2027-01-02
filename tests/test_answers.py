"""Run from the project folder with: python -m pytest. No API key needed."""
import time
from types import SimpleNamespace

from answers import keep_tildes, stream_answer


def chunk(text, finish_reason=None):
    reason = SimpleNamespace(name=finish_reason) if finish_reason else None
    return SimpleNamespace(text=text, candidates=[SimpleNamespace(finish_reason=reason)])


class FakeClient:
    """Stands in for Gemini. Each model has a list of chunks, where an Exception means it breaks there
    and a number means it is silent for that many seconds."""

    def __init__(self, replies):
        self.models = self
        self.replies = replies

    def generate_content_stream(self, model, contents):
        for item in self.replies[model]:
            if isinstance(item, Exception):
                raise item
            if isinstance(item, float):
                time.sleep(item)
                continue
            yield item


def run(**replies):
    result = {}
    text = "".join(stream_answer(FakeClient(replies), list(replies), "prompt", result, wait=0.1))
    return text, result["problem"]


def test_a_complete_answer_has_no_problem():
    assert run(a=[chunk("Hello "), chunk("there", "STOP")]) == ("Hello there", None)


def test_a_busy_or_silent_model_is_skipped():
    good = [chunk("Hi", "STOP")]
    assert run(a=[RuntimeError("busy")], b=good) == ("Hi", None)
    assert run(a=[chunk(None, "SAFETY")], b=good) == ("Hi", None)


def test_no_answer_is_never_silent():
    assert run(a=[chunk(None, "SAFETY")], b=[RuntimeError("busy")]) == ("", "empty")
    assert run(a=[RuntimeError("busy")], b=[RuntimeError("busy")]) == ("", "unreachable")


def test_half_an_answer_is_marked_as_cut_off():
    assert run(a=[chunk("The ticket"), RuntimeError("lost")], b=[chunk("x")]) == ("The ticket", "cut")
    assert run(a=[chunk("The ticket", "MAX_TOKENS")]) == ("The ticket", "cut")


def test_a_silent_model_does_not_keep_the_visitor_waiting():
    good = [chunk("Hi", "STOP")]
    start = time.monotonic()
    assert run(a=[2.0, chunk("Late", "STOP")], b=good) == ("Hi", None)
    assert time.monotonic() - start < 1


def test_a_slow_model_still_answers_if_the_others_cannot():
    assert run(a=[0.3, chunk("Late", "STOP")], b=[RuntimeError("busy")]) == ("Late", None)


def test_answers_of_two_models_are_never_mixed():
    a = [0.15, chunk("A1 "), 0.1, chunk("A2", "STOP")]
    b = [0.1, chunk("B1 "), 0.1, chunk("B2", "STOP")]
    assert run(a=a, b=b) in [("A1 A2", None), ("B1 B2", None)]


def test_tildes_are_not_read_as_crossed_out_text():
    assert keep_tildes("9~10시, 5~6시") == r"9\~10시, 5\~6시"
