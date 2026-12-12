"""Combined retrieval: the components of the explorations that helped, in one ranking.

Setups, all run on the same needs and saved with the top 30 papers of each:
  A, B         the baseline and Setup B of m3/03_run_queries.py
  H3           reciprocal rank fusion (k = 60) of the semantic ranking (S3, chunks of three sentences)
               and Setup B (m3/semantic/03_run_queries.py)
  B-PRF-n20    Setup B expanded with the 20 terms of the 10 best papers of Setup B
               (m3/explorations/query_expansion.py)
  B-boost      Setup B with the metadata boost of IN2 and IN3 (m3/explorations/metadata_filtering.py)
  C-PRF        reciprocal rank fusion (k = 60) of S3 and the expanded query B-PRF-n20
  C-PRF-boost  the same, with the metadata boost also in the lexical ranking
  B-title      Setup B without the double weight of the title, the variant of the ablation with the
               highest MAP (m3/05_run_ablation.py)
  C-all        C-PRF-boost with B-title as the lexical setup: the best option of each exploration

The components keep the parameters they had in their own exploration; none was tuned for the
combination. Needs both Solr cores up and sentence-transformers and nltk installed. Saved to
evaluation/combined/results.csv; results_labeled.csv is created with the labels already given in the
other evaluations and the pairs without a label are listed to be labeled.
"""
import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("query_expansion", Path(__file__).with_name("query_expansion.py"))
qe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qe)

TOP = 30
DEPTH = 100  # papers taken from each ranking before fusion
RRF_K = 60
BOOST = 1.2
FEEDBACK, N_TERMS, BETA = 10, 20, 0.5
OUT_DIR = ROOT / "m3" / "evaluation" / "combined"

CONDITIONS = {  # conditions stated by the needs, as in m3/explorations/metadata_filtering.py
    "IN2": {"st_teff": "[* TO 4000}", "pl_rade": "[* TO 2}"},
    "IN3": {"pl_rade": "[8 TO *]", "pl_orbper": "[* TO 10}"},
}


def boost(need):
    """Multiply the score of the rows that meet every condition of the need."""
    conditions = CONDITIONS.get(need, {})
    if not conditions:
        return {}
    cond = " AND ".join(f"{field}:{value}" for field, value in conditions.items())
    return {"boost": f"if(query($cond,0),{BOOST},1)", "cond": cond}


def without_title_weight(params):
    return {k: v.replace("title_en^2", "title_en") if isinstance(v, str) and k != "bf" else v
            for k, v in params.items()}


def fuse(*rankings, k=RRF_K):
    scores = {}
    for ranking in rankings:
        for rank, bibcode in enumerate(ranking, 1):
            scores[bibcode] = scores.get(bibcode, 0) + 1 / (k + rank)
    return sorted(scores.items(), key=lambda item: -item[1])


def main():
    from sentence_transformers import SentenceTransformer  # slow import, only when running

    papers = qe.load_papers()
    stats = qe.TermStats(papers)
    model = SentenceTransformer(qe.BI_MODEL)

    rows = []
    for need, query in qe.NEEDS.items():
        print(f"{need}...", end=" ", flush=True)
        vector = model.encode(qe.QUERY_PREFIX + query, normalize_embeddings=True).tolist()
        semantic = qe.fetch_semantic(vector, rows=DEPTH)
        b = qe.fetch_bm25(query, qe.B, rows=DEPTH)
        terms = stats.expansion([d["bibcode"] for d in b[:FEEDBACK]], query, N_TERMS)
        expanded = qe.expansion_params(terms, BETA)
        prf = qe.fetch_bm25(query, expanded, rows=DEPTH)
        prf_boost = qe.fetch_bm25(query, {**expanded, **boost(need)}, rows=DEPTH)

        # the same chain on Setup B without the weight of the title
        b_title_params = without_title_weight(qe.B)
        b_title = qe.fetch_bm25(query, b_title_params, rows=DEPTH)
        title_terms = stats.expansion([d["bibcode"] for d in b_title[:FEEDBACK]], query, N_TERMS)
        title_expanded = {**qe.expansion_params(title_terms, BETA), **b_title_params,
                          "bq": qe.expansion_params(title_terms, BETA).get("bq", "")}
        all_lexical = qe.fetch_bm25(query, {**title_expanded, **boost(need)}, rows=DEPTH)

        lexical = {
            "A": qe.fetch_bm25(query, qe.A, rows=TOP),
            "B": b,
            "B-PRF-n20": prf,
            "B-boost": qe.fetch_bm25(query, {**qe.B, **boost(need)}, rows=TOP),
            "B-title": b_title,
        }
        for setup, docs in lexical.items():
            rows += [[need, setup, rank, d["bibcode"], round(d["score"], 2), d["title"], d["abstract"]]
                     for rank, d in enumerate(docs[:TOP], 1)]
        fused = {
            "H3": fuse(semantic, [d["bibcode"] for d in b]),
            "C-PRF": fuse(semantic, [d["bibcode"] for d in prf]),
            "C-PRF-boost": fuse(semantic, [d["bibcode"] for d in prf_boost]),
            "C-all": fuse(semantic, [d["bibcode"] for d in all_lexical]),
        }
        for setup, ranking in fused.items():
            for rank, (bibcode, score) in enumerate(ranking[:TOP], 1):
                title, abstract = papers[bibcode]
                rows.append([need, setup, rank, bibcode, round(score, 4), title, abstract])
        print("done")

    header = ["need", "setup", "rank", "bibcode", "score", "title", "abstract", "relevant"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(row + [""] for row in rows)
    print(f"Saved {len(rows)} results to {OUT_DIR / 'results.csv'}")

    labeled = OUT_DIR / "results_labeled.csv"
    if labeled.exists():
        print(f"{labeled.name} exists and was not overwritten")
        return
    qe.OUT_DIR = OUT_DIR  # known_labels() reads the evaluations of the other folders
    labels = qe.known_labels()
    todo = {}
    with open(labeled, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            label = labels.get((row[0], row[3]), "")
            if not label:
                todo[(row[0], row[3])] = row[5]
            writer.writerow(row + [label])
    print(f"Saved {labeled.name}: {len(todo)} (need, paper) pairs still to label")


if __name__ == "__main__":
    main()
