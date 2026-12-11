"""Per-rule time profile of one replication per formalism and size.

Uses RuleEvaluatorConfig.profile_rules (SimASM 0.9.x) to accumulate, per
named rule, the call count and the wall-clock time spent in the rule
exclusive of nested rule calls. Reports, for each formalism and n, the total
run time and the share of that time taken by the rules that implement the
execution mechanism the paper's Finding 4 names:

  EG   : timing_routine (sort + pop of the FEL), event_routine (dispatch)
  ACD  : scanning_phase_single (scan sweep), timing_phase, executing_phase
  DEVS : select_imminent, route_output, update_event_list (event list rebuild)

Shares are diagnostic (one seed, profiling overhead included); they are not
the Table 5 execution times.

Usage: python scripts/c4_rule_profile.py [--sizes 1,5,20] [--seed 42] [--T 500] [--out results/c4_rule_profile.json]
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package

from simasm.parser.loader import load_file  # noqa: E402
from simasm.runtime.stepper import ASMStepper, StepperConfig  # noqa: E402

MODELS = ROOT / "models"
MECHANISM = {
    "eg": ["timing_routine", "event_routine"],
    "acd": ["scanning_phase_single", "timing_phase", "executing_phase"],
    "devs": ["select_imminent", "route_output", "update_event_list"],
}


def run_one(formalism, n, seed, T):
    path = MODELS / formalism / "tandem" / f"tandem_{n}_{formalism}.simasm"
    lp = load_file(str(path), seed=seed)
    lp.rule_evaluator._config.profile_rules = True
    lp.rule_evaluator.reset_rule_profile()
    st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name),
                    rule_evaluator=lp.rule_evaluator,
                    config=StepperConfig(time_var="sim_clocktime", end_time=T))
    t0 = time.perf_counter()
    st.run_until(T)
    wall = time.perf_counter() - t0
    prof = {k: {"calls": v[0], "inclusive_s": v[1], "exclusive_s": v[2]}
            for k, v in lp.rule_evaluator.rule_profile.items()}
    steps = st.step_count
    named_total = sum(v["exclusive_s"] for v in prof.values())
    mech = {r: prof.get(r, {"calls": 0, "exclusive_s": 0.0}) for r in MECHANISM[formalism]}
    return {
        "formalism": formalism, "n": n, "seed": seed, "T": T,
        "steps": steps, "wall_s": wall, "named_rules_exclusive_s": named_total,
        "mechanism_rules": {r: {"calls": m["calls"], "exclusive_s": m["exclusive_s"],
                                "share_of_wall": m["exclusive_s"] / wall if wall else 0.0}
                            for r, m in mech.items()},
        "mechanism_share_of_wall": sum(m["exclusive_s"] for m in mech.values()) / wall if wall else 0.0,
        "per_step_ms": 1000.0 * wall / steps if steps else 0.0,
        "all_rules": prof,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="1,5,20")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--T", type=float, default=500.0)
    ap.add_argument("--out", default=str(ROOT / "results" / "c4_rule_profile.json"))
    a = ap.parse_args()
    sizes = [int(x) for x in a.sizes.split(",")]
    results = []
    for n in sizes:
        for f in ("eg", "acd", "devs"):
            r = run_one(f, n, a.seed, a.T)
            results.append(r)
            mech = ", ".join(f"{k}={v['share_of_wall']*100:.1f}%" for k, v in r["mechanism_rules"].items())
            print(f"{f:4s} n={n:2d}: steps={r['steps']:6d} wall={r['wall_s']:.2f}s "
                  f"per_step={r['per_step_ms']:.3f}ms mech={r['mechanism_share_of_wall']*100:.1f}% [{mech}]",
                  flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(results, indent=2))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
