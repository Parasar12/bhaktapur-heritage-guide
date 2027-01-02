"""RAG (retrieval-augmented generation) for the Bhaktapur Heritage Guide.

Instead of giving the AI every place file with every question, we first FIND the few
passages that matter and then send only those. The steps, in order:

    1. load_passages()     cut the place files into short passages
    2. embed()             turn text into numbers that capture its meaning
    3. search_by_meaning() find passages whose numbers are close to the question's numbers
       search_by_words()   find passages that share words with the question
    4. combine()           join the two result lists into one
    5. build_prompt()      give the AI only the best passages, numbered so it can cite them

The numbers for the passages are made once, by build_index.py, and saved in INDEX_FILE.
"""
import glob
import hashlib
import math
import os
import re
from collections import Counter

import numpy as np

EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_SIZE = 768        # how many numbers describe each passage
INDEX_FILE = "index/embeddings.npz"
PASSAGES_TO_SEND = 8        # how many passages the AI gets with each question
LONGEST_PASSAGE = 700       # longer sections are cut into several passages (in characters)


# ---------- Step 1: cut the place files into passages ----------
def split_long_section(section):
    """Cut a long section between lines. Every part keeps the heading, so it makes sense alone."""
    if len(section) <= LONGEST_PASSAGE:
        return [section]
    heading, *lines = section.split("\n")
    parts, current = [], heading
    for line in lines:
        if current != heading and len(current) + len(line) > LONGEST_PASSAGE:
            parts.append(current)
            current = heading
        current += "\n" + line
    return parts + [current]


def load_passages(folder="data"):
    """Return a list of passages: the place, the text, and the sources of that place's file."""
    passages = []
    for path in sorted(glob.glob(folder + "/*.txt")):
        with open(path, encoding="utf-8") as f:
            body, sources_text = f.read().split("\nSources:\n")
        place = body.split("\n")[0].replace("Place: ", "")
        sources = re.findall(r"^- (.+): (https?://\S+)", sources_text, flags=re.MULTILINE)
        sections = body.strip().split("\n\n")
        # "Nearby" is one short line of other places' names. On its own it would turn up in
        # searches for those places, so it goes with the opening lines of its own place.
        nearby = [section for section in sections if section.startswith("Nearby:")]
        sections = [section for section in sections if section not in nearby]
        # The map position is for the map, not for answering questions
        sections[0] = re.sub(r"^Map: .*\n", "", sections[0], flags=re.MULTILINE)
        sections[0] = "\n".join([sections[0]] + nearby)
        for section in sections:
            for text in split_long_section(section):
                passages.append({"place": place, "text": text, "sources": sources})
    return passages


# ---------- Step 2: turn text into numbers (embeddings) ----------
def text_for_embedding(passage):
    # gemini-embedding-2 is told the job inside the text: this format means "a document to find"
    return f"title: {passage['place']} | text: {passage['text']}"


def fingerprint(passage):
    """A short code that changes when the passage or the embedding settings change."""
    text = f"{EMBEDDING_MODEL} {EMBEDDING_SIZE} {text_for_embedding(passage)}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def embed(client, texts):
    """Turn each text into a row of numbers with length 1. Similar meanings give similar rows."""
    from google.genai import types
    result = client.models.embed_content(
        model=EMBEDDING_MODEL,
        # Each text needs its own Content. A plain list would be merged into ONE embedding.
        contents=[types.Content(parts=[types.Part(text=text)]) for text in texts],
        config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_SIZE),
    )
    vectors = np.array([item.values for item in result.embeddings], dtype=np.float32)
    if vectors.shape != (len(texts), EMBEDDING_SIZE):
        raise ValueError(f"Expected {len(texts)} embeddings, got an array of shape {vectors.shape}")
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def embed_questions(client, questions):
    return embed(client, [f"task: search result | query: {question}" for question in questions])


def read_index(path=INDEX_FILE):
    """Return the saved embeddings as {fingerprint: numbers}. Empty if there is no index yet."""
    if not os.path.exists(path):
        return {}
    with np.load(path) as saved:
        return dict(zip(saved["fingerprints"].tolist(), saved["vectors"]))


def load_vectors(passages, path=INDEX_FILE):
    """Return one row of numbers per passage, or None if the index is missing or out of date."""
    index = read_index(path)
    fingerprints = [fingerprint(passage) for passage in passages]
    if not passages or any(code not in index for code in fingerprints):
        return None
    return np.array([index[code] for code in fingerprints])


# ---------- Step 3a: search by meaning ----------
def search_by_meaning(question_vector, vectors):
    """Return passage numbers, closest meaning first (cosine similarity)."""
    # All rows have length 1, so multiplying them gives the cosine of the angle between them
    similarity = vectors @ question_vector
    return [int(i) for i in np.argsort(-similarity, kind="stable")]


# ---------- Step 3b: search by words (BM25) ----------
COMMON_WORDS = set("a an and are as at be by can do does for from has have how i in is it its me my of on or "
                   "place should tell that the there this to was were what when where which who why will with "
                   "you about did".split())


def split_words(text):
    # \u0900-\u097F is the Devanagari script. Without it, vowel signs would cut Nepali words apart.
    words = re.findall(r"[\w\u0900-\u097F]+", text.lower())
    # A very simple way to match "festival" with "festivals"
    return [word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
            for word in words if word not in COMMON_WORDS]


def search_by_words(question, passages):
    """Return passage numbers, best word match first. Passages with no shared word are left out.

    This is the BM25 formula: a word counts more when few passages contain it, and
    a match in a short passage counts more than the same match in a long one.
    """
    documents = [Counter(split_words(p["place"] + " " + p["text"])) for p in passages]
    lengths = [sum(document.values()) for document in documents]
    average_length = sum(lengths) / len(lengths)
    scores = [0.0] * len(passages)
    for word in set(split_words(question)):
        found_in = sum(1 for document in documents if word in document)
        rarity = math.log(1 + (len(passages) - found_in + 0.5) / (found_in + 0.5))
        for i, document in enumerate(documents):
            count = document[word]
            scores[i] += rarity * count * 2.5 / (count + 1.5 * (0.25 + 0.75 * lengths[i] / average_length))
    ranked = sorted(range(len(passages)), key=lambda i: -scores[i])
    return [i for i in ranked if scores[i] > 0]


# ---------- Step 4: join the result lists ----------
def combine(result_lists, how_many=PASSAGES_TO_SEND):
    """Reciprocal rank fusion: a passage gets 1/(60 + its position) points from every list."""
    points = Counter()
    for results in result_lists:
        for position, i in enumerate(results[:30], start=1):
            points[i] += 1 / (60 + position)
    return [i for i, _ in points.most_common(how_many)]


def find_passages(client, question, previous_question, passages, vectors):
    """Return the best passages for a question."""
    searches = [question]
    if previous_question:
        # "Who built it?" means nothing alone, so we also search with the question before it
        searches.append(previous_question + " " + question)
    question_vectors = embed_questions(client, searches)
    result_lists = []
    for text, question_vector in zip(searches, question_vectors):
        result_lists.append(search_by_meaning(question_vector, vectors))
        result_lists.append(search_by_words(text, passages))
    return [passages[i] for i in combine(result_lists)]


# ---------- Step 5: the prompt, and the sources behind the answer ----------
# Rules for every answer, with and without the search
ANSWER_RULES = """When a price depends on who the visitor is, give every price and say who pays it, unless the visitor said where they are from. Always show the letters SAARC, even if you also translate the name.
If you answered the question, stop there: do not add what you don't know about other places.
When you don't know the answer, also say who can help, such as the ticket counter or a local guide, and name one thing about this topic or place that you can answer. Never guess the missing fact.
You are talking to the visitor. Notes such as "tell visitors to confirm" or "Safe answer" are for you: follow them by speaking to the visitor directly, in the language of your answer, and never repeat the note itself."""


def list_of_places(passages):
    """One line per place. Always sent, so the AI can plan a visit or suggest places."""
    lines = {}
    for passage in passages:
        # The first passage of every place has its Area and Location lines
        if passage["place"] not in lines:
            facts = dict(line.split(": ", 1) for line in passage["text"].split("\n") if ": " in line)
            lines[passage["place"]] = f"- {passage['place']} ({facts['Area']}): {facts['Location']}"
    return "\n".join(lines.values())


SAME_LANGUAGE = "Reply in the same language the visitor uses."


def build_prompt(question, history, found, passages, reply_rule=SAME_LANGUAGE):
    numbered = "\n\n".join(f"[{number}] {passage['place']}\n{passage['text']}"
                           for number, passage in enumerate(found, start=1))
    return f"""You are a friendly tour guide for Bhaktapur, Nepal.
Answer the visitor's question using ONLY the passages and the list of places below.
If the answer is not there, say you don't know. Do not use anything else you know.
{ANSWER_RULES}
Passages can be about a different place than the one the visitor means. Ignore those.
After each fact from a passage, put that passage's number in square brackets, like [2] or [1][3].
{reply_rule} Always write the passage numbers as [1], [2], [3].
Keep answers clear and well organised. Use short paragraphs or bullet points.

PASSAGES:
{numbered}

ALL THE PLACES IN THIS GUIDE:
{list_of_places(passages)}

CONVERSATION SO FAR:
{history}

VISITOR'S NEW QUESTION: {question}"""


def build_full_prompt(question, history, knowledge, reply_rule=SAME_LANGUAGE):
    """The way without RAG: send every place file. Used when the search is not available."""
    return f"""You are a friendly tour guide for Bhaktapur, Nepal.
{ANSWER_RULES}
Answer the visitor's question using ONLY the information below.
If the answer is not in the information, say you don't know.
{reply_rule}
Keep answers clear and well organised. Use short paragraphs or bullet points.

INFORMATION:
{knowledge}

CONVERSATION SO FAR:
{history}

VISITOR'S NEW QUESTION: {question}"""


CITATION = r"\[(\d+(?:\s*,\s*\d+)*)\]"  # [2] or [1, 3]


def remove_citations(answer):
    """Old answers go into the next prompt, where their passage numbers would mean something else."""
    return re.sub(r"\s*" + CITATION, "", answer)


def cited_passages(answer, found):
    """Return {number: passage} for the passage numbers in the answer. Made-up numbers are ignored."""
    numbers = set()
    for group in re.findall(CITATION, answer):
        numbers.update(int(number) for number in group.split(","))
    return {number: found[number - 1] for number in sorted(numbers) if 1 <= number <= len(found)}


def group_by_place(cited):
    """Return {place: (passage numbers, sources)}, because all passages of a place share its sources."""
    groups = {}
    for number, passage in cited.items():
        numbers, _ = groups.setdefault(passage["place"], ([], passage["sources"]))
        numbers.append(number)
    return groups
