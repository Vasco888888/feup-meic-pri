"""Define the Solr schema of the exoplanets core.

Title and abstract are indexed twice: with a plain analyzer (setup A) and with English stemming
and stop words (setup B), so that the two retrieval setups can be compared on the same index.
"""
import csv
import re
from pathlib import Path
from urllib.parse import quote

import requests

CORE = "http://localhost:8983/solr/exoplanets"
SYNONYMS_FILE = Path(__file__).with_name("synonyms.csv")
SYNONYM_RESOURCE = "exoplanet_terms"
SYNONYM_URL = f"{CORE}/schema/analysis/synonyms/{SYNONYM_RESOURCE}"


def analyzer(filters):
    return {
        "tokenizer": {"class": "solr.StandardTokenizerFactory"},
        "filters": filters,
    }


SIMPLE_INDEX = analyzer([
    {"class": "solr.LowerCaseFilterFactory"},
])
SIMPLE_QUERY = analyzer([
    {"class": "solr.LowerCaseFilterFactory"},
    {"class": "solr.ManagedSynonymGraphFilterFactory", "managed": SYNONYM_RESOURCE},
])
ENGLISH_INDEX = analyzer([
    {"class": "solr.EnglishPossessiveFilterFactory"},
    {"class": "solr.LowerCaseFilterFactory"},
    {"class": "solr.StopFilterFactory", "words": "stopwords.txt", "ignoreCase": "true"},
    {"class": "solr.PorterStemFilterFactory"},
])
ENGLISH_QUERY = analyzer([
    {"class": "solr.EnglishPossessiveFilterFactory"},
    {"class": "solr.LowerCaseFilterFactory"},
    {"class": "solr.ManagedSynonymGraphFilterFactory", "managed": SYNONYM_RESOURCE},
    {"class": "solr.StopFilterFactory", "words": "stopwords.txt", "ignoreCase": "true"},
    {"class": "solr.PorterStemFilterFactory"},
])

SIMPLE = {
    "name": "text_simple",
    "class": "solr.TextField",
    "positionIncrementGap": "100",
    "indexAnalyzer": SIMPLE_INDEX,
    "queryAnalyzer": SIMPLE_QUERY,
}
ENGLISH = {
    "name": "text_english",
    "class": "solr.TextField",
    "positionIncrementGap": "100",
    "indexAnalyzer": ENGLISH_INDEX,
    "queryAnalyzer": ENGLISH_QUERY,
}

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


def load_synonym_groups(path):
    groups = []
    seen_terms = set()
    with open(path, newline="", encoding="utf-8") as source:
        for line_number, row in enumerate(csv.reader(source), 1):
            terms = []
            for value in row:
                terms.append(value.strip().lower())

            if not terms or not any(terms):
                continue
            if any(not term for term in terms):
                raise ValueError(f"{path}:{line_number}: synonym groups cannot contain empty terms")

            for term in terms:
                if not re.fullmatch(r"[\w-]+(?:\s+[\w-]+)*", term):
                    raise ValueError(
                        f"{path}:{line_number}: terms may contain only words, spaces, and hyphens"
                    )
                if term in seen_terms:
                    raise ValueError(f"{path}:{line_number}: {term!r} appears in more than one group")
                seen_terms.add(term)

            if len(terms) < 2:
                raise ValueError(f"{path}:{line_number}: each synonym group needs at least two terms")
            groups.append(terms)
    return groups


def sync_synonyms():
    groups = load_synonym_groups(SYNONYMS_FILE)
    response = requests.get(SYNONYM_URL)
    response.raise_for_status()
    current = response.json()["synonymMappings"]["managedMap"]

    desired = {}
    for group in groups:
        for term in group:
            desired[term] = sorted(group)

    current = {term: sorted(alternatives) for term, alternatives in current.items()}
    if current == desired:
        return

    for term in current:
        requests.delete(f"{SYNONYM_URL}/{quote(term, safe='')}").raise_for_status()
    if desired:
        requests.put(SYNONYM_URL, json=desired).raise_for_status()

    requests.post(
        "http://localhost:8983/solr/admin/cores",
        params={"action": "RELOAD", "core": "exoplanets"},
    ).raise_for_status()


for ftype in (SIMPLE, ENGLISH):
    add_or_replace("field-type", ftype)
for name, ftype, options in FIELDS:
    add_or_replace("field", {"name": name, "type": ftype, **options})
existing = {(c["source"], c["dest"]) for c in requests.get(f"{CORE}/schema/copyfields").json()["copyFields"]}
for src, dest in COPIES:
    if (src, dest) not in existing:
        command({"add-copy-field": {"source": src, "dest": dest}})
sync_synonyms()
print(f"Schema ready: {len(FIELDS)} fields, {len(COPIES)} copy fields")
