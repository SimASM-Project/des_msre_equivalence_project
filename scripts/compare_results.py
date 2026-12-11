#!/usr/bin/env python3
"""
Compare two directories of MSRE result files seed by seed.

Each directory holds <pair>/<name>_results.json files as written by run_msre.py. For every
result file of the new directory, the same file is looked up in the reference directory and
the per-seed entries are compared on the quantities that do not depend on the machine:

    is_equivalent, boundaries_checked (the macro-step count K),
    total_steps_a, total_steps_b (main-rule applications of the two models),
    and, for a failed seed, the reason and index of the failure.

Wall-clock fields are ignored.

Usage:
    python scripts/compare_results.py results results_check
    python scripts/compare_results.py results results_check --pair eg_acd --name tandem

Exit code 0 when every compared seed is identical and nothing is missing, 1 otherwise.
"""

import argparse
import json
import sys
from pathlib import Path

FIELDS = ("is_equivalent", "boundaries_checked", "total_steps_a", "total_steps_b")


def failure_key(entry):
    """Reason and index of a failure, in a form that survives a JSON round trip."""
    f = entry.get("failure")
    if not f:
        return None
    if isinstance(f, dict):
        return (f.get("reason"), f.get("boundary_k"))
    return str(f)


def per_seed(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {r["seed"]: r for r in data.get("per_seed_results", [])}, data


def main():
    ap = argparse.ArgumentParser(description="Compare MSRE result directories seed by seed")
    ap.add_argument("reference", help="directory with the reference results (for example results)")
    ap.add_argument("new", help="directory with the results to check (for example results_check)")
    ap.add_argument("--pair", default=None, help="only this pair (eg_acd, eg_devs, acd_devs)")
    ap.add_argument("--name", default=None, help="only files whose name contains this text")
    ap.add_argument("--verbose", action="store_true", help="list every file, not only the differing ones")
    a = ap.parse_args()

    ref_dir, new_dir = Path(a.reference), Path(a.new)
    files = sorted(p for p in new_dir.rglob("*_results.json")
                   if (not a.pair or p.parent.name == a.pair) and (not a.name or a.name in p.name))
    if not files:
        print(f"No result files found under {new_dir}")
        sys.exit(1)

    n_files = n_seeds = n_same = n_diff = n_missing_file = n_missing_seed = n_errors = 0
    for new_path in files:
        rel = new_path.relative_to(new_dir)
        ref_path = ref_dir / rel
        n_files += 1
        if not ref_path.exists():
            n_missing_file += 1
            print(f"NO REFERENCE  {rel}")
            continue
        new_seeds, _ = per_seed(new_path)
        ref_seeds, _ = per_seed(ref_path)
        diffs = []
        for seed, entry in sorted(new_seeds.items()):
            n_seeds += 1
            if "error" in entry:
                n_errors += 1
                diffs.append(f"seed {seed}: run error: {entry['error']}")
                continue
            ref = ref_seeds.get(seed)
            if ref is None:
                n_missing_seed += 1
                diffs.append(f"seed {seed}: not in the reference")
                continue
            changed = [f"{k} {ref.get(k)} -> {entry.get(k)}" for k in FIELDS if ref.get(k) != entry.get(k)]
            if failure_key(ref) != failure_key(entry):
                changed.append(f"failure {failure_key(ref)} -> {failure_key(entry)}")
            if changed:
                n_diff += 1
                diffs.append(f"seed {seed}: " + "; ".join(changed))
            else:
                n_same += 1
        if diffs:
            print(f"DIFFERENT     {rel}")
            for d in diffs[:10]:
                print(f"    {d}")
            if len(diffs) > 10:
                print(f"    ... and {len(diffs) - 10} more")
        elif a.verbose:
            print(f"identical     {rel}  ({len(new_seeds)} seeds)")

    print(f"\n{n_files} files, {n_seeds} seeds compared: {n_same} identical, {n_diff} different, "
          f"{n_missing_seed} seeds without reference, {n_missing_file} files without reference, "
          f"{n_errors} run errors")
    ok = n_diff == 0 and n_missing_seed == 0 and n_missing_file == 0 and n_errors == 0 and n_same > 0
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
