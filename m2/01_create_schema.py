"""Define the Solr schema of the exoplanets core.

Title and abstract are indexed twice: with a plain analyzer (setup A) and with English stemming
and stop words (setup B), so that the two retrieval setups can be compared on the same index.
"""
import requests

CORE = "http://localhost:8983/solr/exoplanets"

SIMPLE = {"name": "text_simple", "class": "solr.TextField", "positionIncrementGap": "100",
          "analyzer": {"tokenizer": {"class": "solr.StandardTokenizerFactory"},
                       "filters": [{"class": "solr.LowerCaseFilterFactory"}]}}
ENGLISH = {"name": "text_english", "class": "solr.TextField", "positionIncrementGap": "100",
           "analyzer": {"tokenizer": {"class": "solr.StandardTokenizerFactory"},
                        "filters": [{"class": "solr.EnglishPossessiveFilterFactory"},
                                    {"class": "solr.LowerCaseFilterFactory"},
                                    {"class": "solr.StopFilterFactory", "words": "stopwords.txt", "ignoreCase": "true"},
                                    {"class": "solr.PorterStemFilterFactory"}]}}

TEXT = {"indexed": True, "stored": True}
EXACT = {"indexed": True, "stored": True, "docValues": True}
FIELDS = [
    ("title", "text_simple", TEXT), ("abstract", "text_simple", TEXT),
    ("title_en", "text_english", {"indexed": True, "stored": False}),
    ("abstract_en", "text_english", {"indexed": True, "stored": False}),
    ("bibcode", "string", EXACT), ("pl_name", "string", EXACT), ("hostname", "string", EXACT),
    ("discoverymethod", "string", EXACT), ("disc_facility", "string", EXACT), ("st_spectype", "string", EXACT),
    ("pl_pubdate", "string", EXACT), ("default_flag", "pint", EXACT), ("disc_year", "pint", EXACT),
    ("sy_pnum", "pint", EXACT), ("citation_count", "pint", EXACT),
    ("pl_orbper", "pdouble", EXACT), ("pl_rade", "pdouble", EXACT), ("pl_bmasse", "pdouble", EXACT),
    ("pl_eqt", "pdouble", EXACT), ("st_teff", "pdouble", EXACT), ("sy_dist", "pdouble", EXACT),
]
COPIES = [("title", "title_en"), ("abstract", "abstract_en")]


def command(body):
    return requests.post(f"{CORE}/schema", json=body)


def add_or_replace(kind, spec):
    """Create a field or field type, or replace it when it already exists."""
    if not command({f"add-{kind}": spec}).ok:
        command({f"replace-{kind}": spec}).raise_for_status()


for ftype in (SIMPLE, ENGLISH):
    add_or_replace("field-type", ftype)
for name, ftype, options in FIELDS:
    add_or_replace("field", {"name": name, "type": ftype, **options})
existing = {(c["source"], c["dest"]) for c in requests.get(f"{CORE}/schema/copyfields").json()["copyFields"]}
for src, dest in COPIES:
    if (src, dest) not in existing:
        command({"add-copy-field": {"source": src, "dest": dest}})
print(f"Schema ready: {len(FIELDS)} fields, {len(COPIES)} copy fields")
