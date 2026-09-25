#!/usr/bin/env python3
"""
Collect single-model execution times for Table 5 of the paper.

Runs each of the 108 Table-5 models (EG, ACD, DEVS x 36 queueing models)
standalone on the SimASM stepper with the paper's parameters:

    end_time = 500.0, seeds 42..71 (30 replications)

and writes one JSON per model to results/runtime/{formalism}/{model}.json.

Verification: per-seed step counts are deterministic. After each model, the
script compares every replication's step count against the shipped reference
JSON (results/runtime/, collected for the paper) for the same seed, and
reports PASS or a WARNING. A step mismatch means wrong models, wrong
parameters, or a different simasm version; timing numbers are then not
comparable. If no reference JSON exists, the mean step count is checked
against the published Table 5 Total (1% tolerance).

Wall-clock times are machine-dependent. Expect the orderings and approximate
ratios of the paper to replicate, not the absolute values (see README).

Usage:
    # Quick check (about a minute)
    python scripts/collect_runtime.py --models tandem_1_eg tandem_1_acd tandem_1_devs --reps 3

    # Full collection for one formalism (EG ~4 h, ACD ~8 h, DEVS ~15.5 h)
    python scripts/collect_runtime.py --formalism eg

    # Resume after interruption
    python scripts/collect_runtime.py --skip-existing

    # Recommended for sub-second models (CPU frequency boost distorts them)
    python scripts/collect_runtime.py --models tandem_1_eg --warmup 8
"""

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path

try:
    from importlib.metadata import version as pkg_version
except ImportError:  # Python < 3.8
    pkg_version = None

from simasm.parser.loader import load_file
from simasm.runtime.stepper import ASMStepper, StepperConfig

PROJECT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_DIR / "models"
OUT_DIR = PROJECT_DIR / "results" / "runtime"

END_TIME = 500.0
SEEDS = list(range(42, 72))  # 42..71, matching the paper (Table 3)

FORMALISMS = ["eg", "acd", "devs"]
TRAINING_SIZES = [1, 2, 3, 4, 5, 7, 10, 15, 20]
TRAINING_TOPOLOGIES = ["tandem", "feedback", "fork_join"]
HYBRID_CONFIGS = [
    (2, 2), (2, 3), (2, 4),
    (3, 2), (3, 3), (3, 4),
    (4, 2), (4, 3), (4, 4),
]

# Published Table 5 Total column (30-seed mean main-rule applications).
# Fallback verification reference when no shipped runtime JSON is present.
TABLE5_TOTAL = {
    ("tandem", "1"):  {"eg": 1201,  "acd": 2403,  "devs": 1201},
    ("tandem", "2"):  {"eg": 1999,  "acd": 3599,  "devs": 1999},
    ("tandem", "3"):  {"eg": 2795,  "acd": 4794,  "devs": 2795},
    ("tandem", "4"):  {"eg": 3591,  "acd": 5987,  "devs": 3591},
    ("tandem", "5"):  {"eg": 4384,  "acd": 7176,  "devs": 4384},
    ("tandem", "7"):  {"eg": 5966,  "acd": 9547,  "devs": 5966},
    ("tandem", "10"): {"eg": 8326,  "acd": 13087, "devs": 8326},
    ("tandem", "15"): {"eg": 12229, "acd": 18939, "devs": 12229},
    ("tandem", "20"): {"eg": 16089, "acd": 24727, "devs": 16089},
    ("feedback", "1"):  {"eg": 2002,  "acd": 3603,  "devs": 2801},
    ("feedback", "2"):  {"eg": 3589,  "acd": 5984,  "devs": 4384},
    ("feedback", "3"):  {"eg": 5168,  "acd": 8352,  "devs": 5960},
    ("feedback", "4"):  {"eg": 6738,  "acd": 10705, "devs": 7527},
    ("feedback", "5"):  {"eg": 8297,  "acd": 13044, "devs": 9083},
    ("feedback", "7"):  {"eg": 11377, "acd": 17662, "devs": 12156},
    ("feedback", "10"): {"eg": 15921, "acd": 24475, "devs": 16688},
    ("feedback", "15"): {"eg": 23275, "acd": 35502, "devs": 24024},
    ("feedback", "20"): {"eg": 30377, "acd": 46151, "devs": 31110},
    ("fork_join", "1"):  {"eg": 2000,  "acd": 4801,  "devs": 2400},
    ("fork_join", "2"):  {"eg": 3199,  "acd": 5999,  "devs": 3598},
    ("fork_join", "3"):  {"eg": 4398,  "acd": 7198,  "devs": 4797},
    ("fork_join", "4"):  {"eg": 5597,  "acd": 8397,  "devs": 5996},
    ("fork_join", "5"):  {"eg": 6796,  "acd": 9595,  "devs": 7195},
    ("fork_join", "7"):  {"eg": 9194,  "acd": 11993, "devs": 9593},
    ("fork_join", "10"): {"eg": 12791, "acd": 15589, "devs": 13189},
    ("fork_join", "15"): {"eg": 18786, "acd": 21584, "devs": 19184},
    ("fork_join", "20"): {"eg": 24781, "acd": 27578, "devs": 25179},
    ("hybrid", "2_2"): {"eg": 9916,  "acd": 15475, "devs": 10708},
    ("hybrid", "2_3"): {"eg": 12287, "acd": 17844, "devs": 13078},
    ("hybrid", "2_4"): {"eg": 14658, "acd": 20212, "devs": 15448},
    ("hybrid", "3_2"): {"eg": 11466, "acd": 17799, "devs": 12254},
    ("hybrid", "3_3"): {"eg": 13829, "acd": 20160, "devs": 14617},
    ("hybrid", "3_4"): {"eg": 16191, "acd": 22521, "devs": 16979},
    ("hybrid", "4_2"): {"eg": 13003, "acd": 20103, "devs": 13787},
    ("hybrid", "4_3"): {"eg": 15354, "acd": 22452, "devs": 16138},
    ("hybrid", "4_4"): {"eg": 17702, "acd": 24796, "devs": 18485},
}


def env_metadata() -> dict:
    try:
        simasm_ver = pkg_version("simasm") if pkg_version else None
    except Exception:
        simasm_ver = None
    return {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "simasm_version": simasm_ver,
    }


def discover_models(formalism: str, topology_filter: str | None = None) -> list[dict]:
    models: list[dict] = []
    for topology in TRAINING_TOPOLOGIES:
        if topology_filter and topology != topology_filter:
            continue
        for n in TRAINING_SIZES:
            base = f"{topology}_{n}"
            path = MODELS_DIR / formalism / topology / f"{base}_{formalism}.simasm"
            if path.exists():
                models.append({"model": f"{base}_{formalism}", "topology": topology,
                               "size": str(n), "simasm_path": path})
            else:
                print(f"  WARNING: missing model file {path}")
    if topology_filter is None or topology_filter == "hybrid":
        for m, b in HYBRID_CONFIGS:
            base = f"hybrid_{m}_{b}"
            path = MODELS_DIR / formalism / "hybrid" / f"{base}_{formalism}.simasm"
            if path.exists():
                models.append({"model": f"{base}_{formalism}", "topology": "hybrid",
                               "size": f"{m}_{b}", "simasm_path": path})
            else:
                print(f"  WARNING: missing model file {path}")
    return models


def run_single(simasm_path: Path, seed: int, end_time: float) -> dict:
    loaded = load_file(str(simasm_path), seed=seed)
    config = StepperConfig(time_var="sim_clocktime", end_time=end_time)
    main_rule = loaded.rules.get(loaded.main_rule_name)
    stepper = ASMStepper(state=loaded.state, main_rule=main_rule,
                         rule_evaluator=loaded.rule_evaluator, config=config)

    t0 = time.perf_counter()
    stepper.run()
    wall = time.perf_counter() - t0

    dep_raw = loaded.state._variables.get("departure_count")
    try:
        departures = int(dep_raw) if dep_raw is not None else None
    except Exception:
        departures = None
    try:
        final_time = round(float(stepper.sim_time), 4)
    except Exception:
        final_time = None

    return {"seed": seed, "runtime_sec": round(wall, 4),
            "steps": int(stepper.step_count),
            "departures": departures, "final_time": final_time}


def verify(model: dict, formalism: str, reps_out: list[dict],
           end_time: float) -> str:
    """Per-seed step check against the shipped reference JSON; fallback to the
    published Table 5 Total (1% tolerance on the mean)."""
    if end_time != END_TIME:
        return "SKIPPED (non-paper end time)"

    ref_path = OUT_DIR / formalism / f"{model['model']}.json"
    ref = None
    if ref_path.exists():
        try:
            ref = json.loads(ref_path.read_text())
        except Exception:
            ref = None
    if ref and ref.get("end_time") == END_TIME:
        ref_steps = {r["seed"]: r["steps"] for r in ref.get("replications", [])}
        mismatched = [r["seed"] for r in reps_out
                      if r["seed"] in ref_steps and r["steps"] != ref_steps[r["seed"]]]
        checked = sum(1 for r in reps_out if r["seed"] in ref_steps)
        if checked == 0:
            return "SKIPPED (no overlapping seeds in reference)"
        if mismatched:
            return (f"WARNING: step mismatch vs reference on seeds {mismatched} "
                    f"(wrong models, parameters, or simasm version)")
        return f"PASS (per-seed steps match reference, {checked} seeds)"

    expected = TABLE5_TOTAL.get((model["topology"], model["size"]), {}).get(formalism)
    if expected is None:
        return "SKIPPED (no reference available)"
    mean_steps = statistics.mean(r["steps"] for r in reps_out)
    rel = abs(mean_steps - expected) / expected
    if rel > 0.01:
        return (f"WARNING: mean steps {mean_steps:.1f} deviates "
                f"{100*rel:.2f}% from published Total {expected}")
    return f"PASS (mean steps within 1% of published Total, {100*rel:.2f}%)"


def collect_model(model: dict, formalism: str, reps: int, end_time: float,
                  warmup: int) -> dict:
    name = model["model"]
    seeds = SEEDS[:reps]
    print(f"\n  {name}  ({len(seeds)} reps, T={end_time}, "
          f"seeds {seeds[0]}..{seeds[-1]}, warmup={warmup})")
    total_start = time.perf_counter()

    # Untimed warm-up replications: bring the CPU out of its boost window so
    # all timed replications run at steady-state clocks (matters for
    # sub-second models, where boosted early reps skew the mean).
    for _ in range(warmup):
        run_single(model["simasm_path"], seeds[0], end_time)

    reps_out = []
    for i, seed in enumerate(seeds):
        rep = run_single(model["simasm_path"], seed, end_time)
        reps_out.append(rep)
        print(f"    rep {i+1:>2}/{len(seeds)}  seed={seed:<3}  "
              f"rt={rep['runtime_sec']:>8.3f}s  steps={rep['steps']:<6}  "
              f"dep={rep['departures']}")

    total_time = time.perf_counter() - total_start
    runtimes = [r["runtime_sec"] for r in reps_out]
    mean_rt = statistics.mean(runtimes)
    std_rt = statistics.stdev(runtimes) if len(runtimes) > 1 else 0.0
    deps = [r["departures"] for r in reps_out if r["departures"] is not None]
    steps = [r["steps"] for r in reps_out]

    verdict = verify(model, formalism, reps_out, end_time)
    print(f"  verification: {verdict}")

    return {
        "model": name,
        "topology": model["topology"],
        "size": model["size"],
        "formalism": formalism,
        "end_time": end_time,
        "seeds": [r["seed"] for r in reps_out],
        "num_replications": len(reps_out),
        "warmup_replications": warmup,
        "mean_runtime_sec": round(mean_rt, 4),
        "std_runtime_sec": round(std_rt, 4),
        "cv_runtime": round(std_rt / mean_rt, 4) if mean_rt > 0 else None,
        "median_runtime_sec": round(statistics.median(runtimes), 4),
        "mean_steps": round(statistics.mean(steps), 2),
        "mean_departures": round(statistics.mean(deps), 2) if deps else None,
        "total_collection_time_sec": round(total_time, 2),
        "verification": verdict,
        "environment": env_metadata(),
        "replications": reps_out,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect Table 5 execution times (see module docstring)")
    parser.add_argument("--reps", type=int, default=30)
    parser.add_argument("--end-time", type=float, default=END_TIME)
    parser.add_argument("--warmup", type=int, default=0,
                        help="Untimed warm-up replications before the timed ones")
    parser.add_argument("--formalism", type=str, default=None,
                        choices=[None, *FORMALISMS])
    parser.add_argument("--topology", type=str, default=None,
                        choices=[None, "tandem", "feedback", "fork_join", "hybrid"])
    parser.add_argument("--models", nargs="*", default=None,
                        help="Explicit model names (e.g. tandem_1_eg)")
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--out-dir", type=str, default=None,
                        help="Output directory (default: results/runtime). Use a "
                             "separate directory to avoid overwriting the shipped "
                             "reference results.")
    args = parser.parse_args()

    out_base = Path(args.out_dir) if args.out_dir else OUT_DIR

    formalisms = [args.formalism] if args.formalism else FORMALISMS
    all_models = [(f, m) for f in formalisms
                  for m in discover_models(f, args.topology)]
    if args.models:
        wanted = set(args.models)
        all_models = [(f, m) for f, m in all_models if m["model"] in wanted]

    meta = env_metadata()
    print("=" * 70)
    print("  TABLE 5 EXECUTION TIME COLLECTION")
    print("=" * 70)
    print(f"  Models:        {len(all_models)}")
    print(f"  Replications:  {args.reps}")
    print(f"  End time:      {args.end_time}")
    print(f"  Output:        {out_base}")
    print(f"  Python:        {meta['python_version']}  simasm: {meta['simasm_version']}")
    if meta["simasm_version"] is None:
        print("  WARNING: simasm package version could not be determined; "
              "results will not be attributable to a pinned version.")

    warnings = []
    grand_start = time.perf_counter()
    for idx, (formalism, model) in enumerate(all_models):
        out_dir = out_base / formalism
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{model['model']}.json"
        if args.skip_existing and out_path.exists():
            print(f"\n[{idx+1}/{len(all_models)}] {model['model']}  (skipped, exists)")
            continue
        print(f"\n[{idx+1}/{len(all_models)}] {model['model']}")
        result = collect_model(model, formalism, args.reps, args.end_time,
                               args.warmup)
        if result["verification"].startswith("WARNING"):
            warnings.append((model["model"], result["verification"]))
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"  -> {out_path}")

    total = time.perf_counter() - grand_start
    print(f"\nTotal: {total/60:.1f} minutes")
    if warnings:
        print(f"\n{len(warnings)} verification WARNING(s):")
        for name, v in warnings:
            print(f"  {name}: {v}")
        sys.exit(1)
    print("All verifications passed or were skipped.")


if __name__ == "__main__":
    main()
