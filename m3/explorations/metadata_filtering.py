"""Metadata filtering: restrict Setup B to papers whose planet parameters fit the information need.

Experimental question: do the planet parameters, which are indexed but not used by the queries,
improve retrieval for the needs that state physical conditions, and how does the sparsity of
those parameters affect the result?

Each document is an archive row, so the planet and star parameters are indexed with the text
but are not used by Setups A and B. Some needs state physical conditions on the planet or its
star, and those conditions can be written as Solr filter queries (fq) on the numeric fields:

  IN2  M dwarf habitability: a cool star (st_teff < 4000 K) and a rocky planet (pl_rade < 2 R_earth)
  IN3  inflated hot Jupiters: a giant planet (pl_rade >= 8 R_earth) on a short orbit (pl_orbper < 10 d)

The thresholds come from the definition of each need, not from the relevance judgments.
IN1, IN4 and IN5 state no condition on the parameters, so their filtered setups are Setup B.

A filter applies to rows, and results are grouped by bibcode, so a paper is kept when at least
one of its rows satisfies every condition. Many parameters are missing (the radius in 43% of
the rows), so two variants are compared:

  B-filter          a row with a missing value fails the condition (strict)
  B-filter-missing  a row with a missing value passes the condition (lenient)

A filter removes every paper whose rows do not meet the conditions. A third variant boosts
instead of filtering, so a paper with a strong text match but missing or different parameters
can still be ranked:

  B-boost           the score of a row that meets every condition is multiplied by 1.2

With a factor of 2 the top 30 of IN2 is the same as B-filter, because the scores in B's top 30
only range from about 23 to 35. The factor 1.2 keeps about two thirds of the papers of both B and
B-filter, and was chosen from this overlap, before looking at the relevance judgments.

Setups written to the results file for pooled evaluation with ../04_evaluate_results.py:
  A, B, B-filter, B-filter-missing, B-boost

Usage: python m3/explorations/metadata_filtering.py
Saves to m3/evaluation/explorations/metadata_filtering/results.csv.
"""
import csv
from pathlib import Path

import requests

SELECT = "http://localhost:8983/solr/exoplanets/select"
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

# Conditions on the parameters stated by each need, as Solr range queries.
CONDITIONS = {
    "IN2": {"st_teff": "[* TO 4000}", "pl_rade": "[* TO 2}"},
    "IN3": {"pl_rade": "[8 TO *]", "pl_orbper": "[* TO 10}"},
}


def filters(need, allow_missing):
    """One fq per condition, combined in a single row-level query so that all hold on the same row."""
    clauses = []
    for field, value in CONDITIONS.get(need, {}).items():
        if allow_missing:
            clauses.append(f"({field}:{value} OR (*:* -{field}:[* TO *]))")
        else:
            clauses.append(f"{field}:{value}")
    return {"fq": " AND ".join(clauses)} if clauses else {}


BOOST = 1.2


def boost(need):
    """Multiply the score of the rows that meet every condition (query() is 0 for the others)."""
    conditions = CONDITIONS.get(need, {})
    if not conditions:
        return {}
    cond = " AND ".join(f"{field}:{value}" for field, value in conditions.items())
    return {"boost": f"if(query($cond,0),{BOOST},1)", "cond": cond}


def fetch(query, params):
    response = requests.get(SELECT, params={
        "q": query, "defType": "edismax", "fl": "bibcode,title,abstract,score", "rows": TOP,
        "group": "true", "group.field": "bibcode", "group.limit": 1, **params})
    response.raise_for_status()
    return [g["doclist"]["docs"][0] for g in response.json()["grouped"]["bibcode"]["groups"]]


OUT = Path(__file__).resolve().parents[1] / "evaluation" / "explorations" / "metadata_filtering" / "results.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)

n_rows = 0
with open(OUT, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"])
    for need, query in NEEDS.items():
        setups = {
            "A": A,
            "B": B,
            "B-filter": {**B, **filters(need, allow_missing=False)},
            "B-filter-missing": {**B, **filters(need, allow_missing=True)},
            "B-boost": {**B, **boost(need)},
        }
        for setup, params in setups.items():
            for rank, doc in enumerate(fetch(query, params), 1):
                writer.writerow([need, setup, rank, doc["bibcode"], round(doc["score"], 2),
                                 doc["title"], doc["abstract"], ""])
                n_rows += 1

print(f"Saved {n_rows} results to {OUT}")
