"""Run from the project folder with: python -m pytest. No API key needed."""
from types import SimpleNamespace

from answers import keep_tildes, stream_answer


def chunk(text, finish_reason=None):
    reason = SimpleNamespace(name=finish_reason) if finish_reason else None
    return SimpleNamespace(text=text, candidates=[SimpleNamespace(finish_reason=reason)])


class FakeClient:
    """Stands in for Gemini. Each model has a list of chunks, where an Exception means it breaks there."""

    def __init__(self, replies):
        self.models = self
        self.replies = replies

    def generate_content_stream(self, model, contents):
        for item in self.replies[model]:
            if isinstance(item, Exception):
                raise item
            yield item


def run(**replies):
    result = {}
    text = "".join(stream_answer(FakeClient(replies), list(replies), "prompt", result))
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


def test_tildes_are_not_read_as_crossed_out_text():
    assert keep_tildes("9~10시, 5~6시") == r"9\~10시, 5\~6시"
