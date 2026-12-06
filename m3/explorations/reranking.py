"""Cross-encoder reranking of BM25 and hybrid (BM25 + semantic) candidates.

Two reranking setups are compared:
  B-rerank  — top-100 from Setup B reranked with the cross-encoder
  BS-rerank — top-100 from Setup B + top-100 from semantic search (bge-small, chunks
              of 3 sentences) deduplicated and reranked with the cross-encoder.
              BS-rerank widens the candidate pool, recovering relevant documents that
              BM25 alone may rank outside the top-100.

Cross-encoder: cross-encoder/ms-marco-MiniLM-L-12-v2 (12 layers, more accurate than L-6).
Document format passed to the model: "Title: <title>\nAbstract: <abstract>".

Setups written to the results file for pooled evaluation with ../04_evaluate_results.py:
  A         — baseline BM25 (plain fields, no boosts)
  B         — baseline BM25 with stemming + boosts
  B-rerank  — B candidates reranked by the cross-encoder
  BS-rerank — B + semantic candidates reranked by the cross-encoder

Usage: python m3/explorations/reranking.py
Saves to m3/evaluation/explorations/reranking/results.csv.
"""
import csv
import json
from pathlib import Path

import requests
from sentence_transformers import CrossEncoder, SentenceTransformer

BM25_CORE = "http://localhost:8983/solr/exoplanets/select"
SEM_CORE = "http://localhost:8983/solr/exoplanets_semantic/select"
CE_MODEL = "cross-encoder/ms-marco-MiniLM-L-12-v2"
BI_MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
DEPTH = 100
SEM_SIZE = 3   # chunk size used during indexing
TOP = 30

NEEDS = {
    "IN1": "exoplanet atmosphere detection water vapor",
    "IN2": "habitable zone rocky planet M dwarf",
    "IN3": "inflated hot Jupiter radius heating mechanism",
    "IN4": "revised mass radius estimate discrepancy exoplanet",
    "IN5": "exoplanet atmospheric escape mass loss",
}

A = {"qf": "title abstract"}
B = {
    "qf": "title_en^2 abstract_en",
    "bf": "log(sum(citation_count,1))",
    "pf": "title_en^2 abstract_en", "ps": 8,
    "pf2": "title_en^2 abstract_en", "ps2": 3,
    "pf3": "title_en^2 abstract_en", "ps3": 4,
}


def fetch_bm25(query, params, rows=TOP):
    r = requests.get(BM25_CORE, params={
        "q": query, "defType": "edismax", "fl": "bibcode,title,abstract,score",
        "rows": rows, "group": "true", "group.field": "bibcode", "group.limit": 1,
        **params})
    r.raise_for_status()
    return [g["doclist"]["docs"][0] for g in r.json()["grouped"]["bibcode"]["groups"]]


def fetch_semantic(vector, rows=DEPTH):
    r = requests.post(SEM_CORE, data={
        "q": f"{{!knn f=vector topK={rows}}}{json.dumps(vector)}",
        "fq": f"size:{SEM_SIZE}", "fl": "bibcode", "rows": rows})
    r.raise_for_status()
    seen, bibcodes = set(), []
    for doc in r.json()["response"]["docs"]:
        if doc["bibcode"] not in seen:
            seen.add(doc["bibcode"])
            bibcodes.append(doc["bibcode"])
    return bibcodes


def merge_candidates(bm25_docs, sem_bibcodes, papers):
    """Merge BM25 docs with semantic bibcodes, deduplicated, preserving BM25 doc objects."""
    seen = {doc["bibcode"] for doc in bm25_docs}
    merged = list(bm25_docs)
    for bibcode in sem_bibcodes:
        if bibcode not in seen and bibcode in papers:
            title, abstract = papers[bibcode]
            merged.append({"bibcode": bibcode, "title": title, "abstract": abstract, "score": 0.0})
            seen.add(bibcode)
    return merged


def rerank(query, candidates, model):
    pairs = [(query, f"Title: {doc['title']}\nAbstract: {doc['abstract']}") for doc in candidates]
    scores = model.predict(pairs)
    return sorted(zip(scores, candidates), key=lambda x: -x[0])


ROOT = Path(__file__).resolve().parents[2]
papers = {}
with open(ROOT / "data" / "processed" / "collection.jsonl", encoding="utf-8") as f:
    for line in f:
        doc = json.loads(line)
        papers[doc["bibcode"]] = (doc["title"], doc["abstract"])

bi_encoder = SentenceTransformer(BI_MODEL)
cross_encoder = CrossEncoder(CE_MODEL)

OUT = Path(__file__).resolve().parents[1] / "evaluation" / "explorations" / "reranking" / "results.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)

with open(OUT, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"])
    for need, query in NEEDS.items():
        print(f"{need}...", end=" ", flush=True)

        for setup, params in (("A", A), ("B", B)):
            for rank, doc in enumerate(fetch_bm25(query, params), 1):
                writer.writerow([need, setup, rank, doc["bibcode"], round(doc["score"], 2),
                                 doc["title"], doc["abstract"], ""])

        bm25_cands = fetch_bm25(query, B, rows=DEPTH)
        reranked_b = rerank(query, bm25_cands, cross_encoder)
        for rank, (score, doc) in enumerate(reranked_b[:TOP], 1):
            writer.writerow([need, "B-rerank", rank, doc["bibcode"], round(float(score), 4),
                             doc["title"], doc["abstract"], ""])

        vector = bi_encoder.encode(QUERY_PREFIX + query, normalize_embeddings=True).tolist()
        sem_bibcodes = fetch_semantic(vector, rows=DEPTH)
        hybrid_cands = merge_candidates(bm25_cands, sem_bibcodes, papers)
        reranked_bs = rerank(query, hybrid_cands, cross_encoder)
        for rank, (score, doc) in enumerate(reranked_bs[:TOP], 1):
            writer.writerow([need, "BS-rerank", rank, doc["bibcode"], round(float(score), 4),
                             doc["title"], doc["abstract"], ""])

        print("done")

n_rows = len(NEEDS) * (2 + 2) * TOP
print(f"Saved {n_rows} results to {OUT}")