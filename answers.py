"""Gets answers from the AI, and notices when an answer is missing or incomplete."""

# When an answer went wrong: the name of the message to show, from translations/
PROBLEMS = {
    "unreachable": "ai_error",
    "empty": "problem_empty",
    "cut": "problem_cut",
}


def stream_answer(client, models, prompt, result):
    """Yield the answer piece by piece, trying the next model if one is busy or says nothing.

    When it is done, result["problem"] is None if all went well, or a key of PROBLEMS.
    """
    got_empty_answer = False
    for model_name in models:
        started = False
        finish_reason = None
        try:
            for chunk in client.models.generate_content_stream(model=model_name, contents=prompt):
                if chunk.text:
                    started = started or bool(chunk.text.strip())
                    yield chunk.text
                if chunk.candidates and chunk.candidates[0].finish_reason:
                    finish_reason = chunk.candidates[0].finish_reason.name
        except Exception:
            if started:
                result["problem"] = "cut"  # part of an answer is already shown, so stop here
                return
            continue  # this model is busy, try the next one
        if started:
            # "STOP" is the normal end. Anything else, such as "MAX_TOKENS", means it stopped early.
            result["problem"] = None if finish_reason in (None, "STOP") else "cut"
            return
        got_empty_answer = True
    result["problem"] = "empty" if got_empty_answer else "unreachable"


def keep_tildes(text):
    """Markdown crosses out text between two ~ signs, but people write times as 9~10. Show them as typed."""
    return text.replace("~", "\\~")
