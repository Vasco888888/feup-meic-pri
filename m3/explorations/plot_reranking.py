"""Draw the precision-recall figure of the reranking exploration for the report.

Three panels: IN2, where reranking helps, IN3, where it hurts, and the mean over the five needs.
Curves are interpolated at 11 recall levels against the pool of the exploration, with the
functions of ../04_evaluate_results.py.

Usage: python m3/explorations/plot_reranking.py
Reads m3/evaluation/reranking/results_labeled.csv and saves report/pr-curve-reranking.pdf.
"""
import importlib.util
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluation", ROOT / "m3" / "04_evaluate_results.py")
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)

INPUT = ROOT / "m3" / "evaluation" / "reranking" / "results_labeled.csv"
OUT = ROOT / "report" / "pr-curve-reranking.pdf"
STYLES = {
    "A": ("#1f77b4", "o", "-"),
    "B": ("#d95f02", "s", "-"),
    "B-rerank": ("#1b9e77", "^", "-"),
    "BS-rerank": ("#7570b3", "v", "--"),
}

_, curves, _ = evaluation.evaluate(evaluation.load(INPUT))
needs = sorted({need for need, _ in curves})

fig, axes = plt.subplots(1, 3, figsize=(3.4, 1.7), sharey=True)
for ax, panel in zip(axes, ["IN2", "IN3", "Mean"]):
    for setup, (color, marker, line) in STYLES.items():
        if panel == "Mean":
            y = np.mean([curves[(need, setup)] for need in needs], axis=0)
        else:
            y = curves[(panel, setup)]
        ax.plot(evaluation.RECALL_LEVELS, y, color=color, marker=marker, linestyle=line,
                markersize=2.5, linewidth=1, label=setup)
    ax.set_title(panel, fontsize=8, pad=3)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.05)
    ax.set_xticks([0, 0.5, 1])
    ax.set_xticklabels(["0", "0.5", "1"])
    ax.tick_params(labelsize=7, length=2)
    ax.grid(alpha=0.3)
    ax.set_xlabel("Recall", fontsize=8, labelpad=1)
axes[0].set_ylabel("Precision", fontsize=8)
axes[1].legend(fontsize=5, loc="lower left", frameon=False, handlelength=1.2, borderaxespad=0.2)  # empty below the IN3 curves
fig.tight_layout(pad=0.3, w_pad=0.5)
fig.savefig(OUT, bbox_inches="tight", pad_inches=0.03)
print(f"Saved {OUT}")
