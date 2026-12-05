"""Split the abstracts into chunks of sentences, embed them with bge-small and index them in Solr.

Usage: python m3/semantic/02_index_chunks.py [size ...]   (default 3; 0 = whole abstract)
A chunk of `size` sentences slides over the abstract with no overlap; the title is a chunk of its own
when size > 0 and is prepended to the whole abstract when size = 0.
"""
import json
import re
import sys
from pathlib import Path

import requests
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parents[2]
CORE = "http://localhost:8983/solr/exoplanets_semantic"
MODEL = "BAAI/bge-small-en-v1.5"
SIZES = [int(s) for s in sys.argv[1:]] or [3]
BATCH = 500


def chunks(title, abstract, size):
    if size == 0:
        return [f"{title}. {abstract}"]
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", abstract)
    return [title] + [" ".join(sentences[i:i + size]) for i in range(0, len(sentences), size)]


papers = {}
with open(ROOT / "data" / "processed" / "collection.jsonl", encoding="utf-8") as f:
    for line in f:
        doc = json.loads(line)
        papers[doc["bibcode"]] = (doc["title"], doc["abstract"])

model = SentenceTransformer(MODEL)
for size in SIZES:
    requests.post(f"{CORE}/update", params={"commit": "true"},
                  json={"delete": {"query": f"size:{size}"}}).raise_for_status()
    rows = [(bibcode, text) for bibcode, (title, abstract) in papers.items()
            for text in chunks(title, abstract, size)]
    vectors = model.encode([text for _, text in rows], batch_size=64, normalize_embeddings=True,
                           show_progress_bar=False)
    docs = [{"id": f"{bibcode}-{size}-{i}", "bibcode": bibcode, "size": size, "chunk": text,
             "vector": vector.tolist()} for i, ((bibcode, text), vector) in enumerate(zip(rows, vectors))]
    for i in range(0, len(docs), BATCH):
        requests.post(f"{CORE}/update", json=docs[i:i + BATCH]).raise_for_status()
    requests.get(f"{CORE}/update", params={"commit": "true"}).raise_for_status()
    print(f"size {size}: indexed {len(docs):,} chunks of {len(papers):,} papers")
