import json
import os
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

URL = "https://api.adsabs.harvard.edu/v1/search/bigquery"
HEADERS = {"Authorization": f"Bearer {os.environ['ADS_API_TOKEN']}", "Content-Type": "big-query/csv"}
PARAMS = {"q": "*:*", "fl": "bibcode,title,abstract,citation_count", "rows": 2000}
BATCH = 500

bibcodes = pd.read_csv(ROOT / "data" / "processed" / "ps_ads.csv", usecols=["bibcode"], low_memory=False)["bibcode"].unique()

# One bigquery request per batch of bibcodes keeps the number of ADS API calls low
docs = []
for i in range(0, len(bibcodes), BATCH):
    body = "bibcode\n" + "\n".join(bibcodes[i : i + BATCH])
    response = requests.post(URL, params=PARAMS, headers=HEADERS, data=body.encode())
    response.raise_for_status()
    docs += response.json()["response"]["docs"]

with open(ROOT / "data" / "raw" / "ads.json", "w", encoding="utf-8") as f:
    json.dump(docs, f, ensure_ascii=False)
