"""Extended benchmarks of Section V-A5: run every MSRE config under configs/extended/ (ML(B) and QF(theta),
three pairs each) for the given seeds, incrementally, one JSON per config.

Usage: python scripts/extended_benchmarks.py [--seeds 42-71] [--name ml_|qf_] [--out results/extended]
"""
import os
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
CFG = ROOT / "configs" / "extended"
T_END = 500.0

from simasm.verification.run_verification import load_verification_spec  # noqa: E402
from simasm.verification.run_verification_msre import run_single_seed_msre  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="42-71")
    ap.add_argument("--name", default=None)
    ap.add_argument("--out", default=str(ROOT / "results" / "extended"))
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for cfg in sorted(CFG.glob("*_msre.simasm")):
        if a.name and not cfg.name.startswith(a.name):
            continue
        out = out_dir / cfg.name.replace(".simasm", "_results.json")
        res = json.loads(out.read_text()) if out.exists() else {"config": cfg.name, "run_length": T_END, "per_seed_results": []}
        done = {r["seed"] for r in res["per_seed_results"]}
        spec = load_verification_spec(str(cfg))
        for seed in seeds:
            if seed in done:
                continue
            t0 = time.time()
            r = run_single_seed_msre(spec, cfg.parent, seed, T_END)
            f = r.get("failure")
            e = {"seed": seed, "is_equivalent": r["is_equivalent"], "boundaries_checked": r["boundaries_checked"],
                 "total_steps_a": r.get("total_steps_a"), "total_steps_b": r.get("total_steps_b"),
                 "max_boundary_time_diff": r.get("max_boundary_time_diff"), "elapsed_sec": round(time.time() - t0, 1)}
            if f:
                e.update({"boundary_k": f["boundary_k"], "reason": f["reason"], "t_a": f["sim_time_a"], "t_b": f["sim_time_b"]})
            res["per_seed_results"].append(e)
            res["equivalent_count"] = sum(1 for x in res["per_seed_results"] if x["is_equivalent"])
            res["is_equivalent"] = res["equivalent_count"] == len(res["per_seed_results"]) == len(seeds)
            out.write_text(json.dumps(res, indent=1, default=str))
            print(f"{cfg.stem} seed {seed}: {'EQ' if e['is_equivalent'] else 'NOT EQ k=' + str(e['boundary_k']) + ' ' + e['reason']} K={e['boundaries_checked']} ({e['elapsed_sec']}s)", flush=True)
        print(f"== {cfg.stem}: {res['equivalent_count']}/{len(res['per_seed_results'])} equivalent", flush=True)


if __name__ == "__main__":
    main()
