"""Makes the search index for RAG. Run it once, and again whenever you change a file in data/:

    python build_index.py

It needs your GEMINI_API_KEY. Only new or changed passages are sent to Gemini.
Afterwards, commit index/embeddings.npz so the live app can use it.
"""
import os
import time

import numpy as np
from google import genai
from google.genai import errors

from rag import INDEX_FILE, embed, fingerprint, load_passages, read_index, text_for_embedding

BATCH = 20  # passages per request


def embed_with_retry(client, texts):
    for attempt in range(5):
        try:
            return embed(client, texts)
        except errors.APIError as error:
            if error.code not in (429, 500, 503) or attempt == 4:
                raise
            print("  Gemini is busy or the free limit is reached. Waiting 60 seconds...")
            time.sleep(60)


def save(index, passages):
    # Keep only the passages that still exist
    fingerprints = [code for code in map(fingerprint, passages) if code in index]
    os.makedirs(os.path.dirname(INDEX_FILE), exist_ok=True)
    np.savez_compressed(INDEX_FILE, fingerprints=np.array(fingerprints),
                        vectors=np.array([index[code] for code in fingerprints]))


def main():
    passages = load_passages()
    index = read_index()
    missing = [passage for passage in passages if fingerprint(passage) not in index]
    print(f"{len(passages)} passages, {len(missing)} new or changed.")
    client = genai.Client() if missing else None
    for start in range(0, len(missing), BATCH):
        batch = missing[start:start + BATCH]
        vectors = embed_with_retry(client, [text_for_embedding(passage) for passage in batch])
        index.update(zip(map(fingerprint, batch), vectors))
        save(index, passages)  # save as we go, so a stop loses nothing
        print(f"  {start + len(batch)} of {len(missing)} done")
    save(index, passages)
    print("Saved", INDEX_FILE)


if __name__ == "__main__":
    main()
