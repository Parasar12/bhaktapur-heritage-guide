"""Tests the RAG guide with the questions in evaluation/questions.json.

    python evaluate.py search     Does the search find the passage with the answer?
                                  Compares word search, meaning search and both together.
    python evaluate.py answers    Does the AI answer correctly? Compares RAG with sending every file.
                                  Uses about 4 Gemini requests per question. If your free daily limit
                                  runs out, run it again the next day and it carries on.

Run build_index.py first. Without the index, "search" can only test the word search.

In questions.json, "evidence" is a phrase copied from the passage that holds the answer.
Questions without evidence are not covered by the guide: the right answer is "I don't know".
"""
import csv
import glob
import json
import os
import sys
import time

from google import genai
from google.genai import types

import rag

QUESTIONS_FILE = "evaluation/questions.json"
RESULTS_FILE = "evaluation/answers.csv"
ANSWER_MODEL = "gemini-3.5-flash-lite"  # one fixed model for both methods, so the test is fair
JUDGE_MODEL = "gemini-3.5-flash"
COLUMNS = ["question", "language", "method", "correct", "seconds", "prompt_tokens", "answer"]


def load_questions():
    with open(QUESTIONS_FILE, encoding="utf-8") as f:
        return json.load(f)


# ---------- Test 1: the search ----------
def position_of_evidence(results, passages, evidence):
    """1 if the first passage holds the answer, 2 if the second does, ... None if none does."""
    for position, i in enumerate(results, start=1):
        if evidence.lower() in passages[i]["text"].lower():
            return position
    return None


def group_of(item):
    return "Follow-up" if item.get("previous_question") else item["language"]


def test_search():
    questions = [item for item in load_questions() if item["evidence"]]
    passages = rag.load_passages()
    vectors = rag.load_vectors(passages)
    searches = []  # the same texts the app searches for: the question, and with the question before it
    for item in questions:
        texts = [item["question"]]
        if item.get("previous_question"):
            texts.append(item["previous_question"] + " " + item["question"])
        searches.append(texts)

    word_lists = [[rag.search_by_words(text, passages) for text in texts] for texts in searches]
    methods = {"words": word_lists}
    if vectors is None:
        print("No up-to-date index, so only the word search is tested. Run build_index.py first.\n")
    else:
        client = genai.Client()
        meaning_lists = []
        for texts in searches:
            meaning_lists.append([rag.search_by_meaning(v, vectors) for v in rag.embed_questions(client, texts)])
            time.sleep(1)  # stay under the free limit
        methods["meaning"] = meaning_lists
        # Same order as rag.find_passages: meaning, then words, for each text
        methods["both"] = [[ranked for pair in zip(m, w) for ranked in pair]
                           for m, w in zip(meaning_lists, word_lists)]
    print_search_results(questions, passages, methods)


def print_search_results(questions, passages, methods):
    k = rag.PASSAGES_TO_SEND
    groups = ["All"] + list(dict.fromkeys(group_of(item) for item in questions))
    print(f"Hit rate: how often the right passage is in the {k} that are sent.")
    print("MRR: 1.0 if the right passage always comes first, 0.5 if it is usually second, and so on.\n")
    print(f"{'':12}{'questions':>10}" + "".join(f"{name + ' hit':>14}{'MRR':>6}" for name in methods))
    for group in groups:
        rows = [i for i, item in enumerate(questions) if group in ("All", group_of(item))]
        line = f"{group:12}{len(rows):>10}"
        for lists in methods.values():
            positions = [position_of_evidence(rag.combine(lists[i]), passages, questions[i]["evidence"])
                         for i in rows]
            hits = sum(1 for position in positions if position) / len(rows)
            mrr = sum(1 / position for position in positions if position) / len(rows)
            line += f"{hits:>14.0%}{mrr:>6.2f}"
        print(line)


# ---------- Test 2: the answers ----------
def judge(client, item, answer):
    """Ask a second model whether the answer agrees with the expected answer."""
    prompt = f"""You are marking a tour guide's answer. Reply with JSON: {{"correct": true}} or {{"correct": false}}.
It is correct if it gives the main facts of the expected answer and does not contradict them.
The language and extra detail do not matter.
If the expected answer says the guide does not have the information, the answer is correct only if
it says it doesn't know and does not give an invented answer.

QUESTION: {item['question']}
EXPECTED ANSWER: {item['answer']}
GUIDE'S ANSWER: {answer}"""
    reply = client.models.generate_content(
        model=JUDGE_MODEL, contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"))
    return json.loads(reply.text)["correct"] is True


def test_answers():
    questions = load_questions()
    passages = rag.load_passages()
    vectors = rag.load_vectors(passages)
    if vectors is None:
        sys.exit("The index is missing or out of date. Run build_index.py first.")
    knowledge = "\n\n".join(open(path, encoding="utf-8").read() for path in sorted(glob.glob("data/*.txt")))
    client = genai.Client()

    results = []
    if os.path.exists(RESULTS_FILE):
        with open(RESULTS_FILE, encoding="utf-8", newline="") as f:
            results = list(csv.DictReader(f))
    # A follow-up like "Who built it?" is only unique together with the question before it
    label = lambda item: " > ".join(filter(None, [item.get("previous_question"), item["question"]]))
    done = {(row["question"], row["method"]) for row in results}

    try:
        for item in questions:
            for method in ("rag", "everything"):
                if (label(item), method) in done:
                    continue
                previous = item.get("previous_question")
                history = f"Visitor: {previous}\n" if previous else ""
                start = time.time()
                if method == "rag":
                    found = rag.find_passages(client, item["question"], previous, passages, vectors)
                    prompt = rag.build_prompt(item["question"], history, found, passages)
                else:
                    prompt = rag.build_full_prompt(item["question"], history, knowledge)
                reply = client.models.generate_content(model=ANSWER_MODEL, contents=prompt)
                seconds = time.time() - start
                results.append({"question": label(item), "language": item["language"], "method": method,
                                "correct": judge(client, item, reply.text), "seconds": round(seconds, 2),
                                "prompt_tokens": reply.usage_metadata.prompt_token_count,
                                "answer": reply.text})
                save_answers(results)
                print(f"{method:11}{'correct' if results[-1]['correct'] else 'WRONG':9}{label(item)}")
                time.sleep(5)  # stay under the free limit
    except Exception as error:
        print(f"\nStopped early: {error}\nFinished answers are saved. Run this again later to carry on.")
    print_answer_results(results)


def save_answers(results):
    with open(RESULTS_FILE, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(results)


def print_answer_results(results):
    print(f"\n{'':12}{'answers':>9}{'correct':>9}{'seconds':>9}{'tokens sent':>13}")
    for method in ("rag", "everything"):
        rows = [row for row in results if row["method"] == method]
        if rows:
            average = lambda column: sum(float(row[column]) for row in rows) / len(rows)
            correct = sum(str(row["correct"]) == "True" for row in rows) / len(rows)
            print(f"{method:12}{len(rows):>9}{correct:>9.0%}{average('seconds'):>9.1f}{average('prompt_tokens'):>13.0f}")
    print(f"\nEvery answer is in {RESULTS_FILE}. Read some yourself: the judge is an AI and can be wrong.")


if __name__ == "__main__":
    tests = {"search": test_search, "answers": test_answers}
    if len(sys.argv) != 2 or sys.argv[1] not in tests:
        sys.exit(__doc__)
    tests[sys.argv[1]]()
