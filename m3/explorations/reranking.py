"""Cross-encoder reranking of Setup B candidates.

Fetches the top-100 papers from Setup B (BM25 with stemming, phrase boosts and
citation boost) and reranks them with a cross-encoder (cross-encoder/ms-marco-MiniLM-L-6-v2),
which scores each (query, title+abstract) pair jointly rather than independently.

Setups written to the results file so they can be pooled and evaluated with
../04_evaluate_results.py:
  A        — baseline BM25 (plain fields, no boosts)
  B        — baseline BM25 with stemming + boosts
  B-rerank — B candidates reranked by the cross-encoder

Usage: python m3/explorations/reranking.py
Saves to m3/evaluation/explorations/reranking/results.csv.
"""
import csv
from pathlib import Path

import requests
from sentence_transformers import CrossEncoder

CORE = "http://localhost:8983/solr/exoplanets/select"
CE_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
DEPTH = 100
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


def fetch(query, params, rows=TOP):
    r = requests.get(CORE, params={
        "q": query, "defType": "edismax", "fl": "bibcode,title,abstract,score",
        "rows": rows, "group": "true", "group.field": "bibcode", "group.limit": 1,
        **params})
    r.raise_for_status()
    return [g["doclist"]["docs"][0] for g in r.json()["grouped"]["bibcode"]["groups"]]


cross_encoder = CrossEncoder(CE_MODEL)
OUT = Path(__file__).resolve().parents[1] / "evaluation" / "explorations" / "reranking" / "results.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)

with open(OUT, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"])
    for need, query in NEEDS.items():
        for setup, params in (("A", A), ("B", B)):
            for rank, doc in enumerate(fetch(query, params), 1):
                writer.writerow([need, setup, rank, doc["bibcode"], round(doc["score"], 2),
                                 doc["title"], doc["abstract"], ""])

        candidates = fetch(query, B, rows=DEPTH)
        pairs = [(query, f"{doc['title']}. {doc['abstract']}") for doc in candidates]
        scores = cross_encoder.predict(pairs)
        reranked = sorted(zip(scores, candidates), key=lambda x: -x[0])
        for rank, (score, doc) in enumerate(reranked[:TOP], 1):
            writer.writerow([need, "B-rerank", rank, doc["bibcode"], round(float(score), 4),
                             doc["title"], doc["abstract"], ""])

print(f"Saved {len(NEEDS) * (2 * TOP + TOP)} results to {OUT}")
