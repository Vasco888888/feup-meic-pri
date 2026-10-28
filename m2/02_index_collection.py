"""Load data/processed/collection.jsonl into the exoplanets core, one Solr document per row."""
import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CORE = "http://localhost:8983/solr/exoplanets"
BATCH = 1000

docs = []
with open(ROOT / "data" / "processed" / "collection.jsonl", encoding="utf-8") as f:
    for i, line in enumerate(f):
        doc = json.loads(line)
        doc["id"] = str(i)
        docs.append({k: v for k, v in doc.items() if v is not None})

requests.post(f"{CORE}/update", params={"commit": "true"}, json={"delete": {"query": "*:*"}}).raise_for_status()
for i in range(0, len(docs), BATCH):
    requests.post(f"{CORE}/update", json=docs[i : i + BATCH]).raise_for_status()
requests.get(f"{CORE}/update", params={"commit": "true"}).raise_for_status()

count = requests.get(f"{CORE}/select", params={"q": "*:*", "rows": 0}).json()["response"]["numFound"]
print(f"Indexed {count:,} documents")
