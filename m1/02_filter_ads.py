from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"

ps = pd.read_csv(DATA / "raw" / "ps.csv", comment="#", low_memory=False)
# Keep only rows whose reference is an ADS paper, the bibcode is in the link ("%26" encodes "&")
bibcode = ps["pl_refname"].str.extract(r"adsabs\.harvard\.edu/abs/([^/\s]+)/abstract")[0].str.replace("%26", "&")
ps = ps[bibcode.notna()].copy()
ps["bibcode"] = bibcode[bibcode.notna()]

(DATA / "processed").mkdir(exist_ok=True)
ps.to_csv(DATA / "processed" / "ps_ads.csv", index=False)
