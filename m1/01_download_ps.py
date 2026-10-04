import urllib.parse
import urllib.request
from pathlib import Path

# TAP query for the full Planetary Systems table, returned as CSV
URL = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync?" + urllib.parse.urlencode(
    {"query": "select * from ps", "format": "csv"}
)
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "ps.csv"

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
urllib.request.urlretrieve(URL, OUTPUT)
