"""Dispersion of the Table 5 execution times and the replication-level ordering.

Reads results/runtime/<formalism>/<model>.json (30 replications each) and reports:
- the coefficient of variation per model-run and its range,
- in how many configurations EG < ACD < DEVS holds by the means,
- in how many it holds replication by replication (no overlap between the
  slowest EG and the fastest ACD run, nor between the slowest ACD and the
  fastest DEVS run), and which configurations overlap.

Usage: python scripts/c5_timing_dispersion.py
"""
import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "results" / "runtime"
SIZES = {"tandem": [1, 2, 3, 4, 5, 7, 10, 15, 20], "feedback": [1, 2, 3, 4, 5, 7, 10, 15, 20],
         "fork_join": [1, 2, 3, 4, 5, 7, 10, 15, 20],
         "hybrid": ["2_2", "2_3", "2_4", "3_2", "3_3", "3_4", "4_2", "4_3", "4_4"]}

cvs = []
means_order = sep = checked = 0
overlaps, missing = [], []
for topo, sizes in SIZES.items():
    for n in sizes:
        w = {}
        for f in ("eg", "acd", "devs"):
            p = RUNTIME / f / f"{topo}_{n}_{f}.json"
            if p.exists():
                reps = [r["runtime_sec"] for r in json.loads(p.read_text())["replications"]]
                w[f] = reps
                cvs.append((f"{topo}_{n}_{f}", st.pstdev(reps) / st.mean(reps)))
        if len(w) < 3:
            missing.append(f"{topo}_{n}: " + ", ".join(f for f in ("eg", "acd", "devs") if f not in w))
            continue
        checked += 1
        m = {f: st.mean(v) for f, v in w.items()}
        if m["eg"] < m["acd"] < m["devs"]:
            means_order += 1
        no_overlap = min(w["acd"]) > max(w["eg"]) and min(w["devs"]) > max(w["acd"])
        if no_overlap:
            sep += 1
        else:
            overlaps.append((f"{topo}_{n}", "eg/acd overlap" if min(w["acd"]) <= max(w["eg"]) else "",
                             "acd/devs overlap" if min(w["devs"]) <= max(w["acd"]) else ""))
cv_vals = [c for _, c in cvs]
print(f"model-runs: {len(cvs)}; CV min/median/max: {min(cv_vals):.3f} / {st.median(cv_vals):.3f} / {max(cv_vals):.3f}")
print(f"configurations with all three files: {checked}; EG<ACD<DEVS by means: {means_order}; replication by replication (no overlap): {sep}")
print("overlaps:", overlaps)
print("missing:", missing)
