"""Run the information needs on both retrieval setups and save the top papers for manual evaluation.

Results are grouped by paper (bibcode), since all rows of a paper share the same abstract.
The empty `relevant` column is filled by hand (1 = relevant, 0 = not relevant).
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
SETUPS = {
    "A": {"qf": "title abstract"},
    "B": {
            "qf": "title_en^2 abstract_en",
            "bf": "log(sum(citation_count,1))",
            "pf": "title_en^2 abstract_en",
            "ps": 8,
            "pf2": "title_en^2 abstract_en",
            "ps2": 3,
            "pf3": "title_en^2 abstract_en",
            "ps3": 4,
    },
}

OUT = Path(__file__).parent / "evaluation" / "baseline" / "results.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    out = csv.writer(f)
    out.writerow(["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"])
    for need, query in NEEDS.items():
        for setup, params in SETUPS.items():
            response = requests.get(SELECT, params={
                "q": query, "defType": "edismax", "fl": "bibcode,title,abstract,score", "rows": TOP,
                "group": "true", "group.field": "bibcode", "group.limit": 1, **params})
            response.raise_for_status()
            for rank, group in enumerate(response.json()["grouped"]["bibcode"]["groups"], 1):
                doc = group["doclist"]["docs"][0]
                out.writerow([need, setup, rank, doc["bibcode"], round(doc["score"], 2), doc["title"], doc["abstract"], ""])
print(f"Saved {len(NEEDS) * len(SETUPS) * TOP} results to m3/evaluation/baseline/results.csv")
