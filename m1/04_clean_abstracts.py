import html
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def clean(text):
    # Decode entities first (some markup arrives escaped), then remove HTML/XML tags
    text = re.sub(r"</?[A-Za-z][\w:-]*(\s[^<>]*)?>", "", html.unescape(text))
    return re.sub(r"\s+", " ", text).strip()


with open(DATA / "raw" / "ads.json", encoding="utf-8") as f:
    ads = json.load(f)

for doc in ads:
    if "abstract" in doc:
        doc["abstract"] = clean(doc["abstract"])
    doc["title"] = [clean(t) for t in doc["title"]]

with open(DATA / "processed" / "ads_clean.json", "w", encoding="utf-8") as f:
    json.dump(ads, f, ensure_ascii=False)
