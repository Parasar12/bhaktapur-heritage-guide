# How the smart search (RAG) works

RAG means *retrieval-augmented generation*: first **retrieve** the facts that matter, then let the AI **generate** an answer from them. Before RAG, the guide sent all 32 place files to Gemini with every question. That works, but the prompt grows with every place added, and the visitor can't see which file an answer came from.

## The steps

| Step | What happens | Where |
|---|---|---|
| 1. Passages | Each place file is cut at its blank lines into short passages, 166 in all. Each keeps its place name and sources. | `load_passages` |
| 2. Embeddings | Gemini's `gemini-embedding-2` turns each passage into 768 numbers that describe its meaning. Done once and saved in `index/embeddings.npz`. | `build_index.py`, `embed` |
| 3a. Search by meaning | The question becomes 768 numbers too. Passages pointing in nearly the same direction (cosine similarity) come first. | `search_by_meaning` |
| 3b. Search by words | BM25 scores passages that share words with the question. Rare words count more. | `search_by_words` |
| 4. Combine | Reciprocal rank fusion: a passage gets 1/(60 + its position) points from each list. The top 8 win. | `combine` |
| 5. Answer | Gemini gets only those 8 passages, numbered, and must cite them like [2], or say it doesn't know. | `build_prompt` |

All of it is in `rag.py`.

## Why it was built this way

- **Two searches.** The place files are in English, so a word search can't match a Nepali question at all. The embedding model covers over 100 languages, so meaning can cross from Nepali to English. The word search helps with exact names like "Nyatapola".
- **Follow-up questions.** "Who built it?" says nothing alone. The guide also searches with the visitor's previous question in front.
- **A list of all places is always sent.** "I have 3 hours, plan my visit" needs an overview that no 8 passages can give.
- **No vector database.** With 166 passages, NumPy compares them all almost instantly. A database such as ChromaDB is useful with many thousands of passages, but adds a dependency, and older versions of it have had SQLite problems on Streamlit Cloud.
- **It falls back.** If the index is missing or doesn't match the place files, or the search can't be reached, the guide sends everything, as before.

## Testing it

`evaluation/questions.json` has 69 questions: 48 in English, 15 in Nepali and the rest in Hindi, Chinese, Japanese and French. Of these, 6 are follow-ups and 8 have no answer in the guide, to check that it says "I don't know".

**Search test** (`python evaluate.py search`): is the passage with the answer among the 8 that are sent?

| Hit rate | Words | Meaning | Both |
|---|---|---|---|
| All (61 questions) | 62% | 98% | 100% |
| English (37) | 92% | 100% | 100% |
| Nepali (12) | 0% | 100% | 100% |
| Hindi, Chinese, Japanese and French (6) | 0% | 100% | 100% |
| Follow-ups (6) | 67% | 83% | 100% |

These meaning scores come from a **stand-in**, the free model `intfloat/multilingual-e5-small`, because there was no Gemini API key when this was built. Run `python evaluate.py search` to get the scores for Gemini's model, and use those in a report about the app.

Two things to notice:

- The word search finds nothing for questions in other languages. The meaning search is what makes the guide work in Nepali.
- Both together find the most, but do not rank best. The right passage came a little higher with meaning alone (average rank score, MRR: 0.88 against 0.84). The extra hit for both is one follow-up question, so the gain is small.

**Answer test** (`python evaluate.py answers`): RAG against sending everything, on correct answers, seconds and prompt size. Not run yet. By a rough count of 4 characters per token, RAG sends about 1,900 tokens per question instead of about 11,800.

## Limits to mention in a report

- 61 questions is a small test, and 100% on it does not mean the search never misses.
- The questions were written by someone who had read the place files, so real visitors' questions may be harder.
- The Nepali, Hindi, Chinese, Japanese and French questions should be checked by speakers of those languages.
- Correct answers are judged by a second AI model, which can be wrong. Read a sample yourself.
- A passage's sources are those of its whole place file, not of one sentence.
