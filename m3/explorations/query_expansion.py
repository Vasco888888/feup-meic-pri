"""Query expansion with pseudo-relevance feedback: run the information needs and save the top 30 papers.

Setups: A and B (as in m3/03_run_queries.py, so that all are judged and pooled together), B-PRF and
BS-PRF. Both take the top k papers of a first ranking, pick the n terms that best describe them
(stemmed tf-idf centroid, query terms dropped) and add them to Setup B as a boost query with weight
beta. B-PRF takes the feedback papers from Setup B, BS-PRF from semantic retrieval (S3 of
m3/semantic/). Defaults k = 10, n = 10, beta = 0.5; --sweep also runs k = 5, n = 20 and beta = 0.3
(suffixes -k5, -n20, -w0.3). Saved to evaluation/query_expansion/results.csv, with the added terms in
expansion_terms.csv. results_labeled.csv is created with the labels already given in the other
evaluations; --propagate copies each new hand label to the other rows of the same paper.
Needs both Solr cores up and pip install sentence-transformers nltk.
"""
import argparse
import csv
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import requests
from nltk.stem.porter import PorterStemmer

BM25_CORE = "http://localhost:8983/solr/exoplanets/select"
SEM_CORE = "http://localhost:8983/solr/exoplanets_semantic/select"
BI_MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
SEM_SIZE = 3  # chunk size of S3
TOP = 30

K, N_TERMS, BETA = 10, 10, 0.5
SWEEP = [("k5", {"k": 5}), ("n20", {"n": 20}), ("w0.3", {"beta": 0.3})]
MIN_FEEDBACK_DF = 2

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

# English stop words (the Lucene/Solr list plus common function words of abstracts).
STOP = set("""
a an and are as at be but by for if in into is it no not of on or such that the their then there
these they this to was will with we our us its from has have had were been being which who whom
whose what when where why how all any both each few more most other some than too very can could
may might must should would also however here thus using use used based between within without
over under about after before during while both either neither than via per one two three four five
first second new our only same so out up down further most much many several well shows show shown
find found present presented report reported results result study studies paper work data
especially those include including possible considering previously next third depending university
""".split())
# LaTeX commands left in some abstracts (e.g. $R_\\oplus$, \\mathrm{...}).
STOP |= set("mathrm rm oplus odot jup sim times pm frac sqrt approx lesssim gtrsim leq geq mbox text".split())

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "m3" / "evaluation"
OUT_DIR = EVAL / "query_expansion"
stemmer = PorterStemmer(mode=PorterStemmer.ORIGINAL_ALGORITHM)  # the algorithm of Solr's PorterStemFilter
_stem_cache = {}


def stem(word):
    if word not in _stem_cache:
        _stem_cache[word] = stemmer.stem(word)
    return _stem_cache[word]


def tokens(text):
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 3 and w not in STOP]


class TermStats:
    """Stemmed tf-idf vectors of the papers (one document per bibcode)."""

    def __init__(self, papers):
        self.papers = papers
        self.df = Counter()
        self.counts, self.forms = {}, {}
        for bibcode, (title, abstract) in papers.items():
            words = tokens(f"{title} {abstract}")
            stems = [stem(w) for w in words]
            self.counts[bibcode] = Counter(stems)
            forms = defaultdict(Counter)
            for w, s in zip(words, stems):
                forms[s][w] += 1
            self.forms[bibcode] = forms
            self.df.update(set(stems))
        self.n_docs = len(papers)

    def vector(self, bibcode):
        vec = {s: (1 + math.log(tf)) * math.log(self.n_docs / self.df[s])
               for s, tf in self.counts[bibcode].items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {s: v / norm for s, v in vec.items()}

    def expansion(self, feedback, query, n):
        """The n best (surface form, score) terms of the centroid of the feedback papers."""
        feedback = [b for b in feedback if b in self.counts]
        query_stems = {stem(w) for w in re.findall(r"[a-z]+", query.lower())}
        centroid, in_docs, forms = Counter(), Counter(), Counter()
        for bibcode in feedback:
            for s, v in self.vector(bibcode).items():
                centroid[s] += v / len(feedback)
                in_docs[s] += 1
            for s, words in self.forms[bibcode].items():
                for w, c in words.items():
                    forms[(s, w)] += c
        candidates = [(s, v) for s, v in centroid.items()
                      if s not in query_stems and in_docs[s] >= MIN_FEEDBACK_DF]
        candidates.sort(key=lambda item: -item[1])
        terms = []
        for s, v in candidates[:n]:
            surface = max((w for (st, w) in forms if st == s), key=lambda w: forms[(s, w)])
            terms.append((surface, v))
        return terms


def expansion_params(terms, beta):
    """Setup B plus a boost query with the expansion terms, weighted relative to the best term."""
    if not terms:
        return dict(B)
    top = terms[0][1]
    prf = " ".join(f"{w}^{beta * v / top:.3f}" for w, v in terms)
    # The nested edismax would otherwise inherit bq (infinite recursion), bf and the phrase
    # boosts of the request: emptied so the clause holds only the weighted expansion terms.
    nested = "{!edismax qf=$qf mm=0 bq='' bf='' pf='' pf2='' pf3='' v=$prf}"
    return {**B, "bq": nested, "prf": prf}


def fetch_bm25(query, params, rows=TOP):
    r = requests.get(BM25_CORE, params={
        "q": query, "defType": "edismax", "fl": "bibcode,title,abstract,score",
        "rows": rows, "group": "true", "group.field": "bibcode", "group.limit": 1, **params})
    r.raise_for_status()
    return [g["doclist"]["docs"][0] for g in r.json()["grouped"]["bibcode"]["groups"]]


def fetch_semantic(vector, rows):
    """Papers of the nearest chunks of 3 sentences, in order of their best chunk (S3)."""
    r = requests.post(SEM_CORE, data={
        "q": f"{{!knn f=vector topK=500}}{json.dumps(vector)}",
        "fq": f"size:{SEM_SIZE}", "fl": "bibcode", "rows": 500})
    r.raise_for_status()
    bibcodes = []
    for doc in r.json()["response"]["docs"]:
        if doc["bibcode"] not in bibcodes:
            bibcodes.append(doc["bibcode"])
    return bibcodes[:rows]


def load_papers():
    papers = {}
    with open(ROOT / "data" / "processed" / "collection.jsonl", encoding="utf-8") as f:
        for line in f:
            doc = json.loads(line)
            papers.setdefault(doc["bibcode"], (doc["title"], doc["abstract"]))
    return papers


def known_labels():
    """(need, bibcode) -> relevance, from the labeled results of the other M3 evaluations.

    A pair labeled differently in two evaluations is left out, so that it is labeled by hand."""
    seen = defaultdict(set)
    for path in EVAL.glob("*/results_labeled.csv"):
        if path.parent == OUT_DIR:
            continue
        with open(path, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["relevant"] in ("0", "1"):
                    seen[(row["need"], row["bibcode"])].add(row["relevant"])
    for key in sorted(k for k, v in seen.items() if len(v) > 1):
        print(f"  conflicting labels for {key} in the other evaluations: left to label by hand")
    return {key: values.pop() for key, values in seen.items() if len(values) == 1}


def propagate():
    """Copy each label of results_labeled.csv to the other rows of the same (need, paper)."""
    path = OUT_DIR / "results_labeled.csv"
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    labels = {}
    for row in rows:
        if row["relevant"] in ("0", "1"):
            key = (row["need"], row["bibcode"])
            if labels.get(key, row["relevant"]) != row["relevant"]:
                raise SystemExit(f"Conflicting labels for {key}: fix them before propagating")
            labels[key] = row["relevant"]
    todo = set()
    for row in rows:
        row["relevant"] = labels.get((row["need"], row["bibcode"]), "")
        if not row["relevant"]:
            todo.add((row["need"], row["bibcode"]))
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Propagated the labels in {path.name}: {len(todo)} (need, paper) pairs still to label")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sweep", action="store_true", help="also run k = 5, n = 20 and beta = 0.3")
    parser.add_argument("--propagate", action="store_true",
                        help="only copy the labels of results_labeled.csv to the other rows of the same paper")
    args = parser.parse_args()
    if args.propagate:
        propagate()
        return

    from sentence_transformers import SentenceTransformer  # slow import, only when running

    print("Computing term statistics...")
    stats = TermStats(load_papers())
    bi_encoder = SentenceTransformer(BI_MODEL)
    configs = [("", {})] + (SWEEP if args.sweep else [])

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows, term_rows = [], []
    for need, query in NEEDS.items():
        print(f"{need}...", end=" ", flush=True)
        runs = {"A": fetch_bm25(query, A), "B": fetch_bm25(query, B)}
        vector = bi_encoder.encode(QUERY_PREFIX + query, normalize_embeddings=True).tolist()
        sources = {
            "B-PRF": [d["bibcode"] for d in fetch_bm25(query, B, rows=max(K, 10))],
            "BS-PRF": fetch_semantic(vector, rows=max(K, 10)),
        }
        for name, ranking in sources.items():
            for suffix, change in configs:
                k, n, beta = change.get("k", K), change.get("n", N_TERMS), change.get("beta", BETA)
                setup = f"{name}-{suffix}" if suffix else name
                terms = stats.expansion(ranking[:k], query, n)
                runs[setup] = fetch_bm25(query, expansion_params(terms, beta))
                term_rows += [[need, setup, i, w, round(v, 4)] for i, (w, v) in enumerate(terms, 1)]
        for setup, docs in runs.items():
            rows += [[need, setup, rank, d["bibcode"], round(d["score"], 2), d["title"], d["abstract"]]
                     for rank, d in enumerate(docs, 1)]
        print("done")

    header = ["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"]
    with open(OUT_DIR / "results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(row + [""] for row in rows)
    with open(OUT_DIR / "expansion_terms.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["need", "setup", "rank", "term", "score"])
        writer.writerows(term_rows)
    print(f"Saved {len(rows)} results to {OUT_DIR / 'results.csv'} and the terms to expansion_terms.csv")

    labeled = OUT_DIR / "results_labeled.csv"
    if labeled.exists():
        print(f"{labeled.name} exists and was not overwritten")
        return
    labels = known_labels()
    todo = set()
    with open(labeled, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            label = labels.get((row[0], row[3]), "")
            if not label:
                todo.add((row[0], row[3]))
            writer.writerow(row + [label])
    print(f"Saved {labeled.name}: labels copied from the other evaluations, "
          f"{len(todo)} (need, paper) pairs still to label by hand")
    for need in NEEDS:
        count = sum(1 for n, _ in todo if n == need)
        if count:
            print(f"  {need}: {count}")


if __name__ == "__main__":
    main()
