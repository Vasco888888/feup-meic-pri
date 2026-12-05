"""Run the information needs with semantic and hybrid retrieval and save the top 30 papers.

Setups: A and B (as in m3/03_run_queries.py, so that all are judged and pooled together),
S (semantic: chunks of 3 sentences embedded with bge-small, nearest chunk of each paper) and
H-B / H-A (hybrid: reciprocal rank fusion of S with B / with A). Saved in the same format as
03_run_queries.py to evaluation/semantic/results.csv; the empty `relevant` column is filled later.
"""
import csv
import json
from pathlib import Path

import requests
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parents[2]
BM25 = "http://localhost:8983/solr/exoplanets/select"
SEMANTIC = "http://localhost:8983/solr/exoplanets_semantic/select"
MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
CHUNK_SIZE = 3
TOP = 30
DEPTH = 100  # papers taken from each ranking before fusion
RRF_K = 60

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


def bm25(query, params):
    response = requests.get(BM25, params={
        "q": query, "defType": "edismax", "fl": "bibcode,score", "rows": DEPTH,
        "group": "true", "group.field": "bibcode", "group.limit": 1, **params})
    response.raise_for_status()
    return [(g["doclist"]["docs"][0]["bibcode"], g["doclist"]["docs"][0]["score"])
            for g in response.json()["grouped"]["bibcode"]["groups"]]


def semantic(query):
    vector = model.encode(QUERY_PREFIX + query, normalize_embeddings=True).tolist()
    response = requests.post(SEMANTIC, data={
        "q": f"{{!knn f=vector topK=500}}{vector}", "fq": f"size:{CHUNK_SIZE}",
        "fl": "bibcode,score", "rows": 500})
    response.raise_for_status()
    best = {}
    for doc in response.json()["response"]["docs"]:  # chunks come ordered by similarity
        best.setdefault(doc["bibcode"], doc["score"])
    return list(best.items())[:DEPTH]


def fuse(*rankings):
    scores = {}
    for ranking in rankings:
        for rank, (bibcode, _) in enumerate(ranking, 1):
            scores[bibcode] = scores.get(bibcode, 0) + 1 / (RRF_K + rank)
    return sorted(scores.items(), key=lambda item: -item[1])


papers = {}
with open(ROOT / "data" / "processed" / "collection.jsonl", encoding="utf-8") as f:
    for line in f:
        doc = json.loads(line)
        papers[doc["bibcode"]] = (doc["title"], doc["abstract"])

model = SentenceTransformer(MODEL)
OUT = Path(__file__).resolve().parents[1] / "evaluation" / "semantic" / "results.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    out = csv.writer(f)
    out.writerow(["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"])
    for need, query in NEEDS.items():
        a, b, s = bm25(query, A), bm25(query, B), semantic(query)
        rankings = {"A": a, "B": b, "S": s, "H-B": fuse(s, b), "H-A": fuse(s, a)}
        for setup, ranking in rankings.items():
            for rank, (bibcode, score) in enumerate(ranking[:TOP], 1):
                title, abstract = papers[bibcode]
                out.writerow([need, setup, rank, bibcode, round(score, 4 if setup.startswith("H") else 2),
                              title, abstract, ""])
print(f"Saved {len(NEEDS) * 5 * TOP} results to m3/evaluation/semantic/results.csv")
