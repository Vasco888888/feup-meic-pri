"""Draw the precision-recall figure of the query expansion exploration for the report.

Same figure as ../04_evaluate_results.py (one panel per need plus the mean), with Setups A, B, B-PRF
and BS-PRF only. AP and recall are computed against the pool of all setups of the exploration, as
in the metrics of 04_evaluate_results.py.

Usage: python m3/explorations/plot_query_expansion.py
Reads m3/evaluation/query_expansion/results_labeled.csv and saves report/pr-curve-query-expansion.pdf.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluation", ROOT / "m3" / "04_evaluate_results.py")
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)

INPUT = ROOT / "m3" / "evaluation" / "query_expansion" / "results_labeled.csv"
OUT = ROOT / "report" / "pr-curve-query-expansion.pdf"
SETUPS = {"A", "B", "B-PRF", "BS-PRF"}

_, curves, raw = evaluation.evaluate(evaluation.load(INPUT))
keep = [key for key in curves if key[1] in SETUPS]
evaluation.plot({k: curves[k] for k in keep}, {k: raw[k] for k in keep}, OUT)
print(f"Saved {OUT}")
