#!/usr/bin/env python3
"""
Print Table-5-style execution time summaries from results/runtime/.

Default: one grid per topology with the published K/Total/Avg values and the
measured mean Time per formalism.

--compare DIR: compare a local collection (produced with
    collect_runtime.py --out-dir DIR) against the shipped reference results,
printing side-by-side times and per-model ratios. The ratio is your machine's
scaling factor relative to the paper machine; it should be roughly constant
per formalism.

Usage:
    python scripts/summarize_runtime.py
    python scripts/summarize_runtime.py --compare results/runtime_local
"""

import argparse
import json
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
RUNTIME_DIR = PROJECT_DIR / "results" / "runtime"

FORMALISMS = ["eg", "acd", "devs"]
TOPO_ORDER = ["tandem", "feedback", "fork_join", "hybrid"]
SIZE_ORDER = {
    "tandem":    ["1", "2", "3", "4", "5", "7", "10", "15", "20"],
    "feedback":  ["1", "2", "3", "4", "5", "7", "10", "15", "20"],
    "fork_join": ["1", "2", "3", "4", "5", "7", "10", "15", "20"],
    "hybrid":    ["2_2", "2_3", "2_4", "3_2", "3_3", "3_4", "4_2", "4_3", "4_4"],
}

# Published Table 5 values: (topology, size) -> [K, Total_eg, Total_acd, Total_devs]
TABLE5 = {
    ("tandem", "1"):  [801,   1201,  2403,  1201],
    ("tandem", "2"):  [1199,  1999,  3599,  1999],
    ("tandem", "3"):  [1597,  2795,  4794,  2795],
    ("tandem", "4"):  [1995,  3591,  5987,  3591],
    ("tandem", "5"):  [2391,  4384,  7176,  4384],
    ("tandem", "7"):  [3180,  5966,  9547,  5966],
    ("tandem", "10"): [4360,  8326,  13087, 8326],
    ("tandem", "15"): [6309,  12229, 18939, 12229],
    ("tandem", "20"): [8237,  16089, 24727, 16089],
    ("feedback", "1"):  [1201,  2002,  3603,  2801],
    ("feedback", "2"):  [1993,  3589,  5984,  4384],
    ("feedback", "3"):  [2782,  5168,  8352,  5960],
    ("feedback", "4"):  [3566,  6738,  10705, 7527],
    ("feedback", "5"):  [4345,  8297,  13044, 9083],
    ("feedback", "7"):  [5884,  11377, 17662, 12156],
    ("feedback", "10"): [8153,  15921, 24475, 16688],
    ("feedback", "15"): [11825, 23275, 35502, 24024],
    ("feedback", "20"): [15373, 30377, 46151, 31110],
    ("fork_join", "1"):  [801,  2000,  4801,  2400],
    ("fork_join", "2"):  [1200, 3199,  5999,  3598],
    ("fork_join", "3"):  [1599, 4398,  7198,  4797],
    ("fork_join", "4"):  [1998, 5597,  8397,  5996],
    ("fork_join", "5"):  [2398, 6796,  9595,  7195],
    ("fork_join", "7"):  [3197, 9194,  11993, 9593],
    ("fork_join", "10"): [4395, 12791, 15589, 13189],
    ("fork_join", "15"): [6392, 18786, 21584, 19184],
    ("fork_join", "20"): [8389, 24781, 27578, 25179],
    ("hybrid", "2_2"): [3572, 9916,  15475, 10708],
    ("hybrid", "2_3"): [4362, 12287, 17844, 13078],
    ("hybrid", "2_4"): [5152, 14658, 20212, 15448],
    ("hybrid", "3_2"): [4352, 11466, 17799, 12254],
    ("hybrid", "3_3"): [5140, 13829, 20160, 14617],
    ("hybrid", "3_4"): [5926, 16191, 22521, 16979],
    ("hybrid", "4_2"): [5127, 13003, 20103, 13787],
    ("hybrid", "4_3"): [5910, 15354, 22452, 16138],
    ("hybrid", "4_4"): [6692, 17702, 24796, 18485],
}


def load_times(base: Path) -> dict:
    times = {}
    for form in FORMALISMS:
        d = base / form
        if not d.is_dir():
            continue
        for f in d.glob("*.json"):
            try:
                data = json.loads(f.read_text())
            except Exception:
                continue
            # the size is the middle of the model name: tandem_5_eg -> "5", hybrid_2_3_eg -> "2_3"
            size = data["model"][len(data["topology"]) + 1:-(len(form) + 1)]
            times[(data["topology"], size, form)] = data["mean_runtime_sec"]
    return times


def print_summary(times: dict) -> None:
    for topo in TOPO_ORDER:
        print(f"\n--- {topo} ---")
        print(f"{'size':>5} {'K':>7} | {'EG Total':>9} {'Time':>8} | "
              f"{'ACD Total':>9} {'Time':>8} | {'DEVS Total':>10} {'Time':>8}")
        for size in SIZE_ORDER[topo]:
            k, t_eg, t_acd, t_devs = TABLE5[(topo, size)]
            def fmt(form):
                t = times.get((topo, size, form))
                return f"{t:>8.2f}" if t is not None else f"{'--':>8}"
            print(f"{size:>5} {k:>7,} | {t_eg:>9,} {fmt('eg')} | "
                  f"{t_acd:>9,} {fmt('acd')} | {t_devs:>10,} {fmt('devs')}")


def print_compare(local: dict, ref: dict) -> None:
    print(f"\n{'model':<22} {'local (s)':>10} {'paper (s)':>10} {'ratio':>7}")
    print("-" * 53)
    ratios = {f: [] for f in FORMALISMS}
    for topo in TOPO_ORDER:
        for size in SIZE_ORDER[topo]:
            for form in FORMALISMS:
                key = (topo, size, form)
                if key in local and key in ref and ref[key]:
                    r = local[key] / ref[key]
                    ratios[form].append(r)
                    name = f"{topo}_{size}_{form}"
                    print(f"{name:<22} {local[key]:>10.2f} {ref[key]:>10.2f} {r:>7.2f}")
    print("-" * 53)
    for form in FORMALISMS:
        if ratios[form]:
            rs = ratios[form]
            print(f"{form}: mean ratio {sum(rs)/len(rs):.2f} "
                  f"(range {min(rs):.2f} to {max(rs):.2f}, n={len(rs)})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", type=str, default=None,
                        help="Local results directory to compare against the "
                             "shipped reference results")
    args = parser.parse_args()

    ref = load_times(RUNTIME_DIR)
    if not ref:
        print(f"No runtime results found in {RUNTIME_DIR}")
        return

    if args.compare:
        local = load_times(Path(args.compare))
        if not local:
            print(f"No runtime results found in {args.compare}")
            return
        print_compare(local, ref)
    else:
        print_summary(ref)


if __name__ == "__main__":
    main()
