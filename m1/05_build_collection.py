import json
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
COLUMNS = [
    "pl_name", "hostname", "default_flag", "disc_year", "discoverymethod", "disc_facility",
    "pl_orbper", "pl_rade", "pl_bmasse", "pl_eqt", "st_teff", "st_spectype", "sy_pnum", "sy_dist",
    "pl_pubdate", "bibcode",
]

ps = pd.read_csv(DATA / "processed" / "ps_ads.csv", usecols=COLUMNS, low_memory=False)
with open(DATA / "processed" / "ads_clean.json", encoding="utf-8") as f:
    ads = pd.DataFrame(json.load(f))

ads["title"] = ads["title"].str[0]
# Documents without an abstract have no text to retrieve on, so they are dropped
ads = ads.dropna(subset=["abstract"])

# One document per archive row: its parameters plus the abstract of its source paper
collection = ps.merge(ads, on="bibcode", how="inner")
collection.to_json(DATA / "processed" / "collection.jsonl", orient="records", lines=True, force_ascii=False)
