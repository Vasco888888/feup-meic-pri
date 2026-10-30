"""Characterize data/processed/collection.jsonl: size, document properties, term metrics.

Outputs: a text report and a CSV with the term table in data/processed/characterization/,
and the overview figure in report/m1/.

Note on units: the collection has ONE ROW PER ARCHIVE ROW (planet parameter set), so the same
abstract is repeated for every row citing that paper. Text/term metrics are therefore computed on
UNIQUE PAPERS (one abstract per bibcode); row-level figures are reported only for comparison.
"""
import re
from collections import Counter
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "processed" / "characterization"
OUT.mkdir(parents=True, exist_ok=True)

TOKEN = re.compile(r"[a-z]+(?:-[a-z]+)*")
SENTENCE = re.compile(r"[.!?]+(?:\s|$)")
STOPWORDS = set("""a about above after again all also an and any are as at be been being between both but by can
could did do does during each few for from further had has have having he her here his how i if in into is it its
itself may more most my no nor not of on once only or other our out over own same she should so some such than that
the their them then there these they this those through to too under until up us use used using very was we were what
when where which while who whom why will with would you your thus within via among et al however since""".split())

NUMERIC = ["pl_orbper", "pl_rade", "pl_bmasse", "pl_eqt", "st_teff", "sy_pnum", "sy_dist", "citation_count"]

report = []


def emit(title, content=""):
    block = f"\n=== {title} ===\n{content}"
    report.append(block)
    print(block)


def main():
    df = pd.read_json(DATA / "processed" / "collection.jsonl", lines=True, convert_dates=False, dtype=False)
    papers = df.drop_duplicates("bibcode").copy()

    # ---- 1. Collection size ------------------------------------------------------------
    emit("1. Size", "\n".join([
        f"documents (rows)            : {len(df):,}",
        f"unique papers (bibcodes)    : {papers.bibcode.nunique():,}",
        f"unique planets (pl_name)    : {df.pl_name.nunique():,}",
        f"unique host stars           : {df.hostname.nunique():,}",
        f"rows flagged default_flag=1 : {(df.default_flag == 1).sum():,} ({(df.default_flag == 1).mean():.1%})",
    ]))
    per_paper = df.groupby("bibcode").size()
    top = df.groupby("bibcode").size().nlargest(5)
    titles = papers.set_index("bibcode").title
    emit("1b. Rows per paper (abstract duplication)",
         per_paper.describe().round(2).to_string()
         + f"\npapers cited by exactly 1 row: {(per_paper == 1).mean():.1%}"
         + "\ntop papers by number of rows:\n"
         + "\n".join(f"  {n:5d}  {b}  {str(titles[b])[:80]}" for b, n in top.items()))
    per_planet = df.groupby("pl_name").size()
    emit("1c. Rows per planet (parameter sets / references)", per_planet.describe().round(2).to_string())

    # ---- 2. Metadata characteristics ---------------------------------------------------
    emit("2a. Missing values (% of rows)", (df.isna().mean() * 100).round(1).sort_values(ascending=False).to_string())
    num = [c for c in NUMERIC if c in df.columns]
    emit("2b. Numeric fields (rows)", df[num].describe(percentiles=[.05, .5, .95]).T.round(3).to_string())
    emit("2c. Discovery method (rows)", df.discoverymethod.value_counts().to_string())
    emit("2d. Top 10 discovery facilities (rows)", df.disc_facility.value_counts().head(10).to_string())
    emit("2e. Discovery year (rows)", f"range: {int(df.disc_year.min())}-{int(df.disc_year.max())}\n"
         + df.disc_year.value_counts().sort_index().tail(10).to_string())
    pub_year = papers.bibcode.str[:4].astype(int)
    emit("2f. Papers by publication year (from bibcode)",
         f"range: {pub_year.min()}-{pub_year.max()}, median: {int(pub_year.median())}\n"
         + pub_year.value_counts().sort_index().tail(10).to_string())
    emit("2g. Citation count (papers)", papers.citation_count.describe(percentiles=[.5, .9, .99]).round(1).to_string())

    # ---- 3. Document (text) characteristics --------------------------------------------
    raw = [TOKEN.findall(a.lower()) for a in papers.abstract]
    papers["abs_words"] = [len(t) for t in raw]
    papers["abs_chars"] = papers.abstract.str.len()
    papers["abs_sentences"] = papers.abstract.map(lambda s: max(1, len(SENTENCE.findall(s))))
    papers["title_words"] = papers.title.map(lambda s: len(TOKEN.findall(s.lower())))
    row_words = df.abstract.map(lambda s: len(TOKEN.findall(s.lower())))
    emit("3. Document length (unique papers)",
         papers[["abs_words", "abs_chars", "abs_sentences", "title_words"]]
         .describe(percentiles=[.05, .5, .95]).T.round(1).to_string()
         + f"\n\nmean abstract length weighted by rows: {row_words.mean():.1f} words "
           f"(vs {papers.abs_words.mean():.1f} per paper)"
         + f"\nvery short abstracts (<50 words): {(papers.abs_words < 50).sum():,}"
         + f"\nabstracts with a CDS data-access notice: {papers.abstract.str.contains('cdsarc').sum():,}")

    # ---- 4. Term metrics ---------------------------------------------------------------
    docs = [[t for t in d if len(t) > 1 and t not in STOPWORDS] for d in raw]
    N = len(docs)
    cf = Counter(t for d in docs for t in d)
    dfc = Counter(t for d in docs for t in set(d))
    terms = pd.DataFrame({"cf": cf, "df": dfc})
    terms["idf"] = np.log(N / terms.df)
    terms["cf_idf"] = terms.cf * terms.idf
    terms = terms.sort_values("cf", ascending=False)
    n_tokens_raw, n_tokens = sum(map(len, raw)), int(terms.cf.sum())
    V = len(terms)

    emit("4a. Vocabulary", "\n".join([
        f"tokens (all, incl. stopwords)  : {n_tokens_raw:,}",
        f"tokens (stopwords removed)     : {n_tokens:,}",
        f"vocabulary size (types)        : {V:,}",
        f"type/token ratio               : {V / n_tokens:.4f}",
        f"hapax legomena (cf=1)          : {(terms.cf == 1).sum():,} ({(terms.cf == 1).mean():.1%} of vocab)",
        f"terms with df>=5               : {(terms.df >= 5).sum():,}",
        f"terms in >=50% of docs         : {(terms.df >= N / 2).sum():,}",
        f"avg distinct terms per doc     : {np.mean([len(set(d)) for d in docs]):.1f}",
    ]))
    emit("4b. Top 25 terms by collection frequency",
         terms.head(25).assign(df_pct=lambda x: (100 * x.df / N).round(1))[["cf", "df", "df_pct"]].to_string())
    emit("4c. Top 25 distinctive terms (cf x idf, df>=5)",
         terms[terms.df >= 5].nlargest(25, "cf_idf")[["cf", "df", "idf"]].round(2).to_string())

    bigrams = Counter(bg for d in docs for bg in zip(d, d[1:]))
    emit("4d. Top 20 bigrams (after stopword removal)",
         "\n".join(f"  {c:6d}  {a} {b}" for (a, b), c in bigrams.most_common(20)))

    freq = terms.cf.values  # already sorted descending
    ranks = np.arange(1, V + 1)
    lo, hi = 10, min(1000, V)
    zipf = np.polyfit(np.log10(ranks[lo:hi]), np.log10(freq[lo:hi]), 1)[0]
    order = np.random.default_rng(0).permutation(N)
    seen, T, Vg, t = set(), [], [], 0
    for i in order:
        t += len(docs[i])
        seen.update(docs[i])
        T.append(t)
        Vg.append(len(seen))
    beta, logk = np.polyfit(np.log(T), np.log(Vg), 1)
    emit("4e. Statistical laws", f"Zipf slope (ranks {lo}-{hi}): {zipf:.2f}  (about -1 is typical)\n"
         f"Heaps' law: V = {np.exp(logk):.1f} * T^{beta:.2f}  (beta typically 0.4-0.6)")

    # Terms by discovery method: mean TF-IDF over the papers of the method, which take the
    # most frequent method among their rows; terms must occur in at least 5 of those papers
    main_method = df.groupby("bibcode").discoverymethod.agg(lambda s: s.mode()[0])
    lines = []
    for m in main_method.value_counts().head(4).index:
        idx = [i for i, b in enumerate(papers.bibcode) if main_method[b] == m]
        tfidf, support = Counter(), Counter()
        for i in idx:
            for w, c in Counter(docs[i]).items():
                tfidf[w] += c / len(docs[i]) * np.log(N / dfc[w])
                support[w] += 1
        ranked = sorted(((s / len(idx), w) for w, s in tfidf.items() if support[w] >= 5), reverse=True)[:10]
        lines.append(f"{m} ({len(idx):,} papers): " + ", ".join(w for _, w in ranked))
    emit("4f. Distinctive terms by discovery method (top 4 methods)", "\n".join(lines))

    # ---- Save --------------------------------------------------------------------------
    (OUT / "report.txt").write_text("\n".join(report), encoding="utf-8")
    terms.to_csv(OUT / "terms.csv", index_label="term")

    plt.rcParams.update({"font.size": 6.5, "axes.titlesize": 7, "legend.fontsize": 5.5})
    methods = list(df.discoverymethod.value_counts().index[:4]) + ["Other"]
    colors = dict(zip(methods, ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#999999"]))
    label = lambda s: s.where(s.isin(methods), "Other")
    years = range(int(df.disc_year.min()), int(df.disc_year.max()) + 1)

    fig, ax = plt.subplots(1, 4, figsize=(7.2, 2.0))
    pub_year.value_counts().reindex(range(pub_year.min(), pub_year.max() + 1), fill_value=0).plot.bar(ax=ax[0], width=.9)
    ax[0].set(title="Papers per publication year", xlabel="", ylabel="papers")
    ax[1].hist(papers.abs_words, bins=40)
    ax[1].set(title="Abstract length", xlabel="words", ylabel="papers")

    planets = df.drop_duplicates("pl_name")
    per_year = (planets.groupby(["disc_year", label(planets.discoverymethod)]).size().unstack(fill_value=0)
                .reindex(years, fill_value=0)[methods])
    per_year.plot.bar(ax=ax[2], stacked=True, width=.9, color=[colors[m] for m in methods])
    ax[2].set(title="Planets per discovery year", xlabel="", ylabel="planets")
    ax[2].legend(title=None, frameon=False)

    default = df[(df.default_flag == 1) & df.pl_rade.notna() & df.pl_orbper.notna()]
    for m in methods:
        sub = default[label(default.discoverymethod) == m]
        ax[3].scatter(sub.pl_orbper, sub.pl_rade, s=1.5, alpha=.5, color=colors[m], linewidths=0)
    ax[3].set(title="Radius vs. orbital period", xscale="log", yscale="log", xlabel="period (days)", ylabel="radius (Earth radii)")

    for a in ax[:3:2]:
        a.set_xticks(a.get_xticks()[::5])
    fig.tight_layout(pad=.4)
    fig.savefig(DATA.parent / "report" / "m1" / "characterization-overview.pdf")
    print(f"\nSaved report and terms.csv to {OUT} and the figure to report/m1/characterization-overview.pdf")


if __name__ == "__main__":
    main()
