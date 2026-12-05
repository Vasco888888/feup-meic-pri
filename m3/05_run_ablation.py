"""Ablation of setup B: run it without one component at a time, on the same information needs.

Each variant removes one component of setup B and keeps the rest:
  B-english  plain fields instead of the English (stemmed) ones
  B-title    no extra weight on the title
  B-phrase   no phrase boosts
  B-cite     no citation boost
  B-syn      no synonym expansion (the synonyms are removed from the core while this variant runs
             and restored afterwards)

Setups A and B are run again so that all of them are judged and pooled together. Results are saved in
the same format as 03_run_queries.py to evaluation/ablation_b/results.csv.
"""
import csv
from pathlib import Path
from urllib.parse import quote

import requests

CORE = "http://localhost:8983/solr/exoplanets"
SYNONYMS = f"{CORE}/schema/analysis/synonyms/exoplanet_terms"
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


def replace_in_fields(old, new):
    return {k: v.replace(old, new) if isinstance(v, str) and k != "bf" else v for k, v in B.items()}


SETUPS = {
    "A": A,
    "B": B,
    "B-english": replace_in_fields("_en", ""),
    "B-title": replace_in_fields("title_en^2", "title_en"),
    "B-phrase": {k: v for k, v in B.items() if not k.startswith(("pf", "ps"))},
    "B-cite": {k: v for k, v in B.items() if k != "bf"},
}
NO_SYNONYMS = {"B-syn": B}


def reload_core():
    requests.post("http://localhost:8983/solr/admin/cores",
                  params={"action": "RELOAD", "core": "exoplanets"}).raise_for_status()


def search(query, params):
    response = requests.get(f"{CORE}/select", params={
        "q": query, "defType": "edismax", "fl": "bibcode,title,abstract,score", "rows": TOP,
        "group": "true", "group.field": "bibcode", "group.limit": 1, **params})
    response.raise_for_status()
    return [group["doclist"]["docs"][0] for group in response.json()["grouped"]["bibcode"]["groups"]]


def run(out, setups):
    for need, query in NEEDS.items():
        for setup, params in setups.items():
            for rank, doc in enumerate(search(query, params), 1):
                out.writerow([need, setup, rank, doc["bibcode"], round(doc["score"], 2),
                              doc["title"], doc["abstract"], ""])


OUT = Path(__file__).parent / "evaluation" / "ablation_b" / "results.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    out = csv.writer(f)
    out.writerow(["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"])
    run(out, SETUPS)

    saved = requests.get(SYNONYMS).json()["synonymMappings"]["managedMap"]
    try:
        for term in saved:
            requests.delete(f"{SYNONYMS}/{quote(term, safe='')}").raise_for_status()
        reload_core()
        run(out, NO_SYNONYMS)
    finally:
        requests.put(SYNONYMS, json=saved).raise_for_status()
        reload_core()

print(f"Saved {len(NEEDS) * (len(SETUPS) + len(NO_SYNONYMS)) * TOP} results to m3/evaluation/ablation_b/results.csv")
