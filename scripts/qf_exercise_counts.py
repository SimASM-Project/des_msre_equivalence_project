"""Exercise counts of the queue-threshold feedback models QF(theta) from the EG run.

For each theta and seed the EG translation (models/eg/extended/qf_T<theta>_eg.simasm)
is run for the MSRE run length (500.0) and every step is classified from the state difference:
a completion at station 2 (Finish_2) is a step in which server_count_2 drops by one; it is a
return if queue_count_1 rises in the same step and a departure if departure_count rises
(exactly one of the two happens; the script asserts it). It also counts the alignment states
(the state before each clock advance, plus the final state) and, when available, prints K of
the QF MSRE runs (results/extended/qf_T<theta>_<pair>_msre_results.json) next to K of the
benchmark feedback_2 for the same seed (results/eg_acd/feedback_2_eg_acd_msre_results.json).

Usage: python scripts/qf_exercise_counts.py [--thetas 1,2] [--seeds 42-44]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
PUBLIC = ROOT
QF_RESULTS = ROOT / "results" / "extended"
BENCH_RESULTS = PUBLIC / "results" / "eg_acd" / "feedback_2_eg_acd_msre_results.json"
T_END = 500.0

from simasm.parser.loader import load_file
from simasm.runtime.stepper import ASMStepper, StepperConfig

VARS = ("queue_count_1", "server_count_1", "queue_count_2", "server_count_2", "departure_count")


def run(theta, seed):
    path = PUBLIC / "models" / "eg" / "extended" / f"qf_T{theta}_eg.simasm"
    lp = load_file(str(path), seed=seed)
    st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name),
                    rule_evaluator=lp.rule_evaluator,
                    config=StepperConfig(time_var="sim_clocktime", end_time=T_END))
    snap = lambda s: {v: int(s.get_var(v)) for v in VARS}  # noqa: E731
    s = st.current_state()
    prev, prev_t = snap(s), s.get_var("sim_clocktime")
    c = {"finish_2": 0, "returns": 0, "departures": 0, "returns_waiting": 0, "arrivals": 0,
         "alignment_states": 0, "steps": 0, "max_occ1_at_return": -1}
    while st.can_step():
        st.step()
        c["steps"] += 1
        s = st.current_state()
        cur, t = snap(s), s.get_var("sim_clocktime")
        if t > prev_t:
            c["alignment_states"] += 1
            prev_t = t
        if cur["server_count_2"] == prev["server_count_2"] - 1:
            c["finish_2"] += 1
            ret = cur["queue_count_1"] == prev["queue_count_1"] + 1
            dep = cur["departure_count"] == prev["departure_count"] + 1
            assert ret != dep, (theta, seed, prev, cur)
            if ret:
                c["returns"] += 1
                occ = prev["queue_count_1"] + prev["server_count_1"]
                assert occ < theta, (theta, seed, occ)
                c["max_occ1_at_return"] = max(c["max_occ1_at_return"], occ)
                if prev["server_count_1"] >= 5:
                    c["returns_waiting"] += 1      # returning entity had to queue (impossible for theta <= 5)
            else:
                c["departures"] += 1
                assert prev["queue_count_1"] + prev["server_count_1"] >= theta, (theta, seed, prev)
        elif cur["queue_count_1"] == prev["queue_count_1"] + 1 and cur["server_count_2"] == prev["server_count_2"]:
            c["arrivals"] += 1
        prev = cur
    c["alignment_states"] += 1   # final state
    c["final_departure_count"] = prev["departure_count"]
    assert c["final_departure_count"] == c["departures"]
    return c


def parse_seeds(s):
    if "-" in s:
        a, b = s.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in s.split(",")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--thetas", default="1,2")
    ap.add_argument("--seeds", default="42-44")
    a = ap.parse_args()
    qf = {}
    for p in QF_RESULTS.glob("qf_T*_msre_results.json"):
        model, pair = p.name[:5], p.name[6:-len("_msre_results.json")]
        qf.setdefault(model, {})[pair] = json.loads(p.read_text(encoding="utf-8"))["per_seed_results"]
    bench = {}
    if BENCH_RESULTS.exists():
        bench = {r["seed"]: r["boundaries_checked"] for r in json.loads(BENCH_RESULTS.read_text(encoding="utf-8"))["per_seed_results"]}
    print(f"EG runs, run length {T_END}")
    print("theta seed  finish_2 returns departures  ret%  arrivals  align_states  K_qf(eg_acd/eg_devs/acd_devs)  K_feedback_2(eg_acd)")
    for theta in [int(t) for t in a.thetas.split(",")]:
        for seed in parse_seeds(a.seeds):
            c = run(theta, seed)
            ks = []
            for pair in ("eg_acd", "eg_devs", "acd_devs"):
                rs = [r for r in qf.get(f"qf_T{theta}", {}).get(pair, []) if r["seed"] == seed]
                ks.append(str(rs[0]["boundaries_checked"]) if rs else "-")
            pct = 100.0 * c["returns"] / c["finish_2"] if c["finish_2"] else 0.0
            print(f"{theta:5d} {seed:4d}  {c['finish_2']:8d} {c['returns']:7d} {c['departures']:10d}  {pct:4.1f}  "
                  f"{c['arrivals']:8d}  {c['alignment_states']:12d}  {'/'.join(ks):>22s}  {bench.get(seed, '-'):>10}")
            assert c["returns_waiting"] == 0


if __name__ == "__main__":
    main()
