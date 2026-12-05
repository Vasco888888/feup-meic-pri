"""Compute retrieval metrics from the manually labeled results.

Reads evaluation/baseline/results_labeled.csv (the `relevant` column must be filled with 1/0) and, for each
information need and each retrieval setup, computes:

  * P@5, P@10, P@20 and P@30 - precision in the top 5 / 10 / 20 / 30 results
  * AP            - average precision
  * MAP           - mean of AP over all information needs (one value per setup)
  * the precision-recall curve (raw points and 11-point interpolated curve)

Outputs (written to the same folder as the input file):
  * metrics.csv    - one row per (need, setup), plus a MAP row per setup
  * pr_curves.png  - precision-recall curves, one panel per need plus the mean curve

Note on recall: only the top-30 results of each run were judged, so the total number of
relevant documents in the collection is unknown. Recall and AP are therefore computed
relative to the relevant documents found in the judged top-30 lists, i.e. the pool of
relevant documents for a need is the relevant documents retrieved by the setups being
compared (pooling). AP is the sum of the precision values at the ranks of relevant
documents divided by the number of relevant documents in that pool. With --per-run, the
denominator is instead the number of relevant documents in each run's own top 30.
"""
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

DEFAULT_INPUT = Path(__file__).parent / "evaluation" / "baseline" / "results_labeled.csv"
CUTOFFS = (5, 10, 20, 30)
RECALL_LEVELS = np.linspace(0, 1, 11)


def load(path):
    df = pd.read_csv(path)
    missing = {"need", "setup", "rank", "relevant"} - set(df.columns)
    if missing:
        raise SystemExit(f"Missing columns in {path}: {sorted(missing)}")
    if df["relevant"].isna().any():
        raise SystemExit(f"{int(df['relevant'].isna().sum())} rows still have an empty 'relevant' value.")
    if not df["relevant"].isin([0, 1]).all():
        raise SystemExit("The 'relevant' column must contain only 0 or 1.")
    df["relevant"] = df["relevant"].astype(int)
    return df.sort_values(["need", "setup", "rank"])


def precision_at_k(rels, k):
    return sum(rels[:k]) / k


def average_precision(rels, n_relevant):
    """Sum of precision at each relevant rank, divided by the size of the relevant pool."""
    hits, total = 0, 0.0
    for i, rel in enumerate(rels, 1):
        if rel:
            hits += 1
            total += hits / i
    return total / n_relevant if n_relevant else 0.0


def pr_points(rels, n_relevant):
    """(recall, precision) after every rank."""
    points, hits = [], 0
    for i, rel in enumerate(rels, 1):
        hits += rel
        points.append((hits / n_relevant if n_relevant else 0.0, hits / i))
    return points


def interpolated(points):
    """Standard 11-point interpolation: max precision at any recall >= each level."""
    return np.array([max([p for r, p in points if r >= level], default=0.0) for level in RECALL_LEVELS])


def evaluate(df, pooled=True):
    rows, curves, raw = [], {}, {}
    for need, g_need in df.groupby("need"):
        # Pool of relevant documents for this need = relevant bibcodes found by any setup.
        pool = set(g_need.loc[g_need["relevant"] == 1, "bibcode"])
        for setup, g in g_need.groupby("setup"):
            rels = g["relevant"].tolist()
            n_relevant = len(pool) if pooled else sum(rels)
            row = {"need": need, "setup": setup, "relevant_retrieved": sum(rels), "n_relevant": n_relevant}
            for k in CUTOFFS:
                row[f"P@{k}"] = precision_at_k(rels, k)
            row["AP"] = average_precision(rels, n_relevant)
            rows.append(row)
            raw[(need, setup)] = pr_points(rels, n_relevant)
            curves[(need, setup)] = interpolated(raw[(need, setup)])
    metrics = pd.DataFrame(rows)
    cols = [f"P@{k}" for k in CUTOFFS] + ["AP"]
    mean = metrics.groupby("setup")[cols].mean().reset_index()
    mean.insert(0, "need", "MAP")
    metrics = pd.concat([metrics, mean], ignore_index=True)
    return metrics, curves, raw


def plot(curves, raw, out_path):
    needs = sorted({n for n, _ in curves})
    setups = sorted({s for _, s in curves})
    panels = needs + ["Mean"]
    ncols = 3
    nrows = -(-len(panels) // ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(5 * ncols, 4 * nrows), squeeze=False)
    palette = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    colors = {setup: palette[i % len(palette)] for i, setup in enumerate(setups)}
    dashes = {setup: "-" if i < len(palette) else "--" for i, setup in enumerate(setups)}  # repeated colors are dashed
    for ax, panel in zip(axes.flat, panels):
        for setup in setups:
            if panel == "Mean":
                y = np.mean([curves[(n, setup)] for n in needs], axis=0)
                label = f"Setup {setup}"
            else:
                y = curves[(panel, setup)]
                label = f"Setup {setup}"
                recall, precision = zip(*raw[(panel, setup)])
                ax.scatter(recall, precision, s=18, alpha=0.5, color=colors[setup])
            ax.plot(RECALL_LEVELS, y, marker="o", markersize=4, color=colors[setup], linestyle=dashes[setup], label=label)
        ax.set_title("Mean over needs (11-point interpolated)" if panel == "Mean" else f"{panel}")
        ax.set_xlabel("Recall")
        ax.set_ylabel("Precision")
        ax.set_xlim(0, 1.02)
        ax.set_ylim(0, 1.05)
        ax.grid(alpha=0.3)
        ax.legend(loc="lower left")
    for ax in axes.flat[len(panels):]:
        ax.axis("off")
    fig.suptitle("Precision-recall curves (lines: 11-point interpolated; dots: raw points per rank)")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("input", nargs="?", default=DEFAULT_INPUT, type=Path, help="labeled results CSV")
    parser.add_argument("--per-run", action="store_true",
                        help="use each run's own relevant count (instead of the pooled count) as the "
                             "denominator of AP and recall")
    args = parser.parse_args()

    df = load(args.input)
    metrics, curves, raw = evaluate(df, pooled=not args.per_run)

    out_dir = args.input.parent
    metrics.to_csv(out_dir / "metrics.csv", index=False, float_format="%.4f")
    plot(curves, raw, out_dir / "pr_curves.png")

    print(metrics.to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"\nSaved {out_dir / 'metrics.csv'} and {out_dir / 'pr_curves.png'}")


if __name__ == "__main__":
    main()
