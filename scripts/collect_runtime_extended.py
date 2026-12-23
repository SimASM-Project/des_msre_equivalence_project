#!/usr/bin/env python3
"""
Collect execution times of the 15 extended models for the Time columns of Table 6.

The models are the merge line ML(B), B in {1, 2, 4}, and the threshold
feedback QF(theta), theta in {1, 2}, each in EG, ACD, and DEVS
(models/<formalism>/extended/). The measurement is the one of
collect_runtime.py for Table 5: the same stepper, horizon 500, seeds 42 to
71, untimed warm-up runs first. The times in the paper were collected in
the same sitting as those of Table 5.

Each model writes one JSON to <out>/<formalism>/<model>.json. After each
model, the per-seed step counts are compared with the shipped reference
(results/runtime_extended/), which they must match exactly.

Usage:
    # Quick check
    python scripts/collect_runtime_extended.py --models ml_1_eg ml_1_acd ml_1_devs --reps 3

    # Full collection (about 8 minutes on the machine of the paper)
    python scripts/collect_runtime_extended.py --reps 30 --warmup 2 --out-dir results/runtime_extended_local
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_runtime as cr  # noqa: E402  (same measurement as Table 5)

REF_DIR = cr.PROJECT_DIR / "results" / "runtime_extended"
BASES = ["ml_1", "ml_2", "ml_4", "qf_T1", "qf_T2"]


def verify(name: str, formalism: str, reps_out: list[dict]) -> str:
    ref_path = REF_DIR / formalism / f"{name}.json"
    if not ref_path.exists():
        return "SKIPPED (no reference)"
    ref = {r["seed"]: r["steps"] for r in json.loads(ref_path.read_text())["replications"]}
    mismatched = [r["seed"] for r in reps_out if r["seed"] in ref and r["steps"] != ref[r["seed"]]]
    checked = sum(1 for r in reps_out if r["seed"] in ref)
    if mismatched:
        return f"WARNING: step mismatch vs reference on seeds {mismatched}"
    return f"PASS (per-seed steps match reference, {checked} seeds)"


def collect(path: Path, name: str, formalism: str, reps: int, warmup: int) -> dict:
    seeds = cr.SEEDS[:reps]
    print(f"\n  {name}  ({len(seeds)} reps, T={cr.END_TIME}, seeds {seeds[0]}..{seeds[-1]}, warmup={warmup})")
    start = time.perf_counter()
    for _ in range(warmup):
        cr.run_single(path, seeds[0], cr.END_TIME)
    reps_out = []
    for i, seed in enumerate(seeds):
        rep = cr.run_single(path, seed, cr.END_TIME)
        reps_out.append(rep)
        print(f"    rep {i+1:>2}/{len(seeds)}  seed={seed:<3}  rt={rep['runtime_sec']:>8.3f}s  steps={rep['steps']}")
    runtimes = [r["runtime_sec"] for r in reps_out]
    mean_rt = statistics.mean(runtimes)
    std_rt = statistics.stdev(runtimes) if len(runtimes) > 1 else 0.0
    verdict = verify(name, formalism, reps_out)
    print(f"  verification: {verdict}")
    return {
        "model": name,
        "topology": "extended",
        "formalism": formalism,
        "end_time": cr.END_TIME,
        "seeds": seeds,
        "num_replications": len(reps_out),
        "warmup_replications": warmup,
        "mean_runtime_sec": round(mean_rt, 4),
        "std_runtime_sec": round(std_rt, 4),
        "cv_runtime": round(std_rt / mean_rt, 4) if mean_rt > 0 else None,
        "median_runtime_sec": round(statistics.median(runtimes), 4),
        "mean_steps": round(statistics.mean(r["steps"] for r in reps_out), 2),
        "total_collection_time_sec": round(time.perf_counter() - start, 2),
        "verification": verdict,
        "environment": cr.env_metadata(),
        "replications": reps_out,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Collect Table 6 execution times (see module docstring)")
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--warmup", type=int, default=2)
    ap.add_argument("--models", nargs="*", default=None, help="e.g. ml_1_eg qf_T2_devs")
    ap.add_argument("--out-dir", default=str(cr.PROJECT_DIR / "results" / "runtime_extended_local"),
                    help="Output directory. The default keeps the shipped reference untouched.")
    a = ap.parse_args()
    out = Path(a.out_dir)
    jobs = [(f, f"{b}_{f}") for f in cr.FORMALISMS for b in BASES]
    if a.models:
        jobs = [j for j in jobs if j[1] in set(a.models)]
    print(f"EXTENDED MODELS: {len(jobs)} models, {a.reps} reps, warm-up {a.warmup}, T = {cr.END_TIME}\noutput: {out}")
    t0 = time.perf_counter()
    warnings = []
    for i, (f, name) in enumerate(jobs, 1):
        path = cr.MODELS_DIR / f / "extended" / f"{name}.simasm"
        if not path.exists():
            sys.exit(f"missing model file {path}")
        print(f"\n[{i}/{len(jobs)}] {name}")
        r = collect(path, name, f, a.reps, a.warmup)
        if r["verification"].startswith("WARNING"):
            warnings.append((name, r["verification"]))
        (out / f).mkdir(parents=True, exist_ok=True)
        (out / f / f"{name}.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
    print(f"\nTotal: {(time.perf_counter() - t0) / 60:.1f} minutes")
    for name, v in warnings:
        print(f"  {name}: {v}")


if __name__ == "__main__":
    main()
