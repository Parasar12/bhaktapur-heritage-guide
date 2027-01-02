"""Run from the project folder with: python -m pytest. No API key needed."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

import rag

PASSAGES = rag.load_passages()


class FakeClient:
    """Stands in for Gemini: texts that share words get similar numbers."""

    def __init__(self):
        self.models = self

    def embed_content(self, model, contents, config):
        rows = []
        for content in contents:
            row = np.full(rag.EMBEDDING_SIZE, 0.001)
            for word in rag.split_words(content.parts[0].text):
                row[sum(map(ord, word)) * 31 % rag.EMBEDDING_SIZE] += 1
            rows.append(SimpleNamespace(values=row.tolist()))
        return SimpleNamespace(embeddings=rows)


def fake_vectors():
    return rag.embed(FakeClient(), [rag.text_for_embedding(p) for p in PASSAGES])


def test_no_line_of_the_place_files_is_lost():
    import glob
    in_passages = "\n".join(p["text"] for p in PASSAGES)
    for path in glob.glob("data/*.txt"):
        body = open(path, encoding="utf-8").read().split("\nSources:\n")[0]
        for line in body.split("\n"):
            assert line.startswith("Map: ") or line in in_passages, (path, line)


def test_passages_are_short_and_have_sources():
    for passage in PASSAGES:
        assert passage["sources"], passage["place"]
        assert len(passage["text"]) <= rag.LONGEST_PASSAGE + 100, passage["text"]


def test_word_search_finds_exact_names():
    best = PASSAGES[rag.search_by_words("spiny babbler", PASSAGES)[0]]
    assert best["place"] == "Ranikot"


def test_nepali_words_are_not_cut_apart():
    assert rag.split_words("न्यातपोल मन्दिर") == ["न्यातपोल", "मन्दिर"]


def test_combine_prefers_passages_found_by_both_searches():
    assert rag.combine([[1, 2, 3], [3, 4, 5]], how_many=1) == [3]


def test_follow_up_question_uses_the_question_before_it():
    found = rag.find_passages(FakeClient(), "Who built it?", "Tell me about Nyatapola Temple.",
                              PASSAGES, fake_vectors())
    assert len(found) == rag.PASSAGES_TO_SEND
    assert any("Built by: King Bhupatindra Malla" in p["text"] for p in found)


def test_only_real_passage_numbers_count_as_sources():
    found = PASSAGES[:3]
    assert list(rag.cited_passages("Built in 1702 [2]. Tall [1, 3]. Made up [9].", found)) == [1, 2, 3]
    assert rag.remove_citations("Built in 1702 [2]. Tall [1, 3].") == "Built in 1702. Tall."


def test_each_place_is_listed_once_under_an_answer():
    first = PASSAGES[0]
    other = next(p for p in PASSAGES if p["place"] != first["place"])
    groups = rag.group_by_place({1: first, 2: other, 4: first})
    assert groups == {first["place"]: ([1, 4], first["sources"]), other["place"]: ([2], other["sources"])}


def test_prompt_lists_every_place():
    prompt = rag.build_prompt("Plan my visit", "", PASSAGES[:2], PASSAGES)
    assert all(p["place"] in prompt for p in PASSAGES)


def test_one_merged_embedding_is_refused():
    class MergingClient(FakeClient):
        def embed_content(self, model, contents, config):
            return super().embed_content(model, contents[:1], config)
    with pytest.raises(ValueError):
        rag.embed(MergingClient(), ["one", "two"])


def test_index_is_used_only_when_complete(tmp_path):
    path = tmp_path / "embeddings.npz"
    vectors = fake_vectors()
    codes = np.array([rag.fingerprint(p) for p in PASSAGES])
    np.savez_compressed(path, fingerprints=codes, vectors=vectors)
    assert np.allclose(rag.load_vectors(PASSAGES, path), vectors)
    np.savez_compressed(path, fingerprints=codes[1:], vectors=vectors[1:])
    assert rag.load_vectors(PASSAGES, path) is None
    assert rag.load_vectors(PASSAGES, tmp_path / "missing.npz") is None


def test_the_evidence_for_every_test_question_exists():
    with open("evaluation/questions.json", encoding="utf-8") as f:
        for item in json.load(f):
            if item["evidence"]:
                assert any(item["evidence"].lower() in p["text"].lower() for p in PASSAGES), item["question"]


def test_both_prompts_ask_for_every_price():
    passages = rag.load_passages()
    with_search = rag.build_prompt("How much is the ticket?", "", passages[:2], passages)
    without_search = rag.build_full_prompt("How much is the ticket?", "", "All the files")
    assert all("give every price and say who pays it" in prompt for prompt in (with_search, without_search))
