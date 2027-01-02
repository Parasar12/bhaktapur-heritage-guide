"""Gets answers from the AI, and notices when an answer is missing or incomplete."""
import queue
import threading
import time

# What the visitor reads when an answer went wrong
PROBLEMS = {
    "unreachable": "Sorry, I couldn't reach the AI right now. Please try again in a minute.",
    "empty": "Sorry, the AI gave no answer to this. Please try again, or ask in another way.",
    "cut": "This answer was cut off before the end.",
}


# How long the first words may take before the next model is asked too. They normally take about 6 seconds.
SECONDS_TO_WAIT = 8


def read_answer(client, model_name, prompt, events, stop):
    """Put the pieces of one model's answer in events, then how it ended. Runs in the background."""
    started = False
    finish_reason = None
    try:
        for chunk in client.models.generate_content_stream(model=model_name, contents=prompt):
            if stop.is_set():
                return  # another model was faster
            if chunk.text:
                started = started or bool(chunk.text.strip())
                events.put((model_name, "text", chunk.text))
            if chunk.candidates and chunk.candidates[0].finish_reason:
                finish_reason = chunk.candidates[0].finish_reason.name
    except Exception:
        events.put((model_name, "end", "cut" if started else "unreachable"))
        return
    if not started:
        events.put((model_name, "end", "empty"))
    else:
        # "STOP" is the normal end. Anything else, such as "MAX_TOKENS", means it stopped early.
        events.put((model_name, "end", None if finish_reason in (None, "STOP") else "cut"))


def stream_answer(client, models, prompt, result, wait=SECONDS_TO_WAIT):
    """Yield the answer piece by piece, from the first model that starts to answer.

    The next model is asked when one fails, says nothing, or is silent for too long. A slow model
    keeps its chance: whichever speaks first gives the whole answer, and the others are ignored.
    When it is done, result["problem"] is None if all went well, or a key of PROBLEMS.
    """
    events = queue.Queue()
    stop = threading.Event()
    not_asked = list(models)
    still_busy = set()
    speaker = None  # the model whose answer the visitor sees
    got_empty_answer = False

    def ask_next_model():
        model_name = not_asked.pop(0)
        still_busy.add(model_name)
        threading.Thread(target=read_answer, args=(client, model_name, prompt, events, stop),
                         daemon=True).start()
        return time.monotonic() + wait  # when to ask the one after it

    try:
        deadline = ask_next_model()
        while still_busy:
            # Only watch the clock while nobody has spoken and there is another model to ask
            watch_clock = speaker is None and not_asked
            try:
                model_name, kind, value = events.get(
                    timeout=max(0, deadline - time.monotonic()) if watch_clock else None)
            except queue.Empty:
                deadline = ask_next_model()
                continue
            if kind == "text":
                if speaker is None and value.strip():
                    speaker = model_name
                if model_name == speaker:
                    yield value
                continue
            still_busy.remove(model_name)
            if model_name == speaker:
                result["problem"] = value
                return
            got_empty_answer = got_empty_answer or value == "empty"
            if speaker is None and not_asked:
                deadline = ask_next_model()
        result["problem"] = "empty" if got_empty_answer else "unreachable"
    finally:
        stop.set()


def keep_tildes(text):
    """Markdown crosses out text between two ~ signs, but people write times as 9~10. Show them as typed."""
    return text.replace("~", "\\~")
