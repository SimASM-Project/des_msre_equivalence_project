"""How many of the 20n atomic propositions are distinguishing in the benchmark runs.

A proposition distinguishes states only if it is true at some alignment state
and false at another during the run. For each configuration this script runs
the EG model (the three translations have identical labels at alignment
states, Theorem 4 and the results of Section V), records queue length and
busy-server count of every station at every alignment state (the last state
before each clock advance, plus the final state), and counts, over the
seeds given, the propositions of eq. (ap) that take both truth values:
  QueueLen_i = k (0 <= k <= 10), QueueLen_i >= 11, QueueNonEmpty_i,
  BusyCnt_i = k (0 <= k <= c), ServerBusy_i.
It also reports the maximum queue length and busy count observed.

Usage: python scripts/c6_distinguishing_props.py [--seeds 42] [--seeds 42-71] [--configs tandem_1,...]
       [--out results/c6_distinguishing_props.json]
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package

from simasm.parser.loader import load_file
from simasm.runtime.stepper import ASMStepper, StepperConfig

MODELS = ROOT / "models" / "eg"
SIZES = [1, 2, 3, 4, 5, 7, 10, 15, 20]
HYBRID = ["2_2", "2_3", "2_4", "3_2", "3_3", "3_4", "4_2", "4_3", "4_4"]
C = 5          # service capacity
KMAX = 10      # QueueLen_i = k for k <= KMAX, plus QueueLen_i >= KMAX + 1
T_END = 500.0


def all_configs():
    out = []
    for topo in ("tandem", "feedback", "fork_join"):
        out += [f"{topo}_{n}" for n in SIZES]
    out += [f"hybrid_{h}" for h in HYBRID]
    return out


def model_path(name):
    topo = name.rsplit("_", 1)[0] if not name.startswith("hybrid") else "hybrid"
    return MODELS / topo / f"{name}_eg.simasm"


def station_vars(src):
    """Station index -> (queue variable, busy-count variable).

    Tandem, feedback, and fork-join models name station i queue_count_i /
    server_count_i. The hybrid model names its m tandem stations that way and
    its b branches branch_queue_j / branch_server_j, which are taken as
    stations m+1 .. m+b, as in the MSRE configs."""
    q = {int(m): f"queue_count_{m}" for m in re.findall(r"^var queue_count_(\d+):", src, re.M)}
    s = {int(m): f"server_count_{m}" for m in re.findall(r"^var server_count_(\d+):", src, re.M)}
    m_t = max(q) if q else 0
    for j in re.findall(r"^var branch_queue_(\d+):", src, re.M):
        q[m_t + int(j)] = f"branch_queue_{j}"
    for j in re.findall(r"^var branch_server_(\d+):", src, re.M):
        s[m_t + int(j)] = f"branch_server_{j}"
    return dict(sorted(q.items())), dict(sorted(s.items()))


def run(name, seed, obs):
    path = model_path(name)
    src = path.read_text(encoding="utf-8", errors="replace")
    qs, ss = station_vars(src)
    lp = load_file(str(path), seed=seed)
    st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name),
                    rule_evaluator=lp.rule_evaluator,
                    config=StepperConfig(time_var="sim_clocktime", end_time=T_END))

    def snapshot():
        s = st.current_state()
        return ([s.get_var(v) for v in qs.values()], [s.get_var(v) for v in ss.values()])

    def record(q, b):
        for i, v in zip(qs, q):
            obs["q"].setdefault(i, set()).add(min(int(v), KMAX + 1))
            obs["qmax"][i] = max(obs["qmax"].get(i, 0), int(v))
        for i, v in zip(ss, b):
            obs["b"].setdefault(i, set()).add(int(v))
            obs["bmax"][i] = max(obs["bmax"].get(i, 0), int(v))

    prev_t = st.current_state().get_var("sim_clocktime")
    prev = snapshot()
    while st.can_step():
        st.step()
        t = st.current_state().get_var("sim_clocktime")
        if t > prev_t:
            record(*prev)       # the state before the advance was an alignment state
            prev_t = t
        prev = snapshot()
    record(*prev)               # final state
    return qs, ss


def count(obs, qs, ss):
    n = len(qs)
    dist = {"QueueLen=k": 0, "QueueLen>=11": 0, "QueueNonEmpty": 0, "BusyCnt=k": 0, "ServerBusy": 0}
    for i in qs:
        vals = obs["q"].get(i, set())
        # a proposition is distinguishing if it is both true and false at some alignment states
        for k in range(0, KMAX + 1):
            if k in vals and len(vals) > 1:
                dist["QueueLen=k"] += 1
        if (KMAX + 1) in vals and len(vals) > 1:
            dist["QueueLen>=11"] += 1
        if 0 in vals and any(v > 0 for v in vals):
            dist["QueueNonEmpty"] += 1
    for i in ss:
        vals = obs["b"].get(i, set())
        for k in range(0, C + 1):
            if k in vals and len(vals) > 1:
                dist["BusyCnt=k"] += 1
        if 0 in vals and any(v > 0 for v in vals):
            dist["ServerBusy"] += 1
    total = {"QueueLen=k": 11 * n, "QueueLen>=11": n, "QueueNonEmpty": n, "BusyCnt=k": (C + 1) * n, "ServerBusy": n}
    return dist, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="42")
    ap.add_argument("--configs", default=None)
    ap.add_argument("--out", default=str(ROOT / "results" / "c6_distinguishing_props.json"))
    a = ap.parse_args()
    if "-" in a.seeds:
        lo, hi = a.seeds.split("-")
        seeds = list(range(int(lo), int(hi) + 1))
    else:
        seeds = [int(x) for x in a.seeds.split(",")]
    configs = a.configs.split(",") if a.configs else all_configs()
    results = []
    for name in configs:
        obs = {"q": {}, "b": {}, "qmax": {}, "bmax": {}}
        for seed in seeds:
            qs, ss = run(name, seed, obs)
        dist, total = count(obs, qs, ss)
        n = len(qs)
        d_sum, t_sum = sum(dist.values()), sum(total.values())
        r = {"config": name, "n_stations": n, "seeds": seeds, "distinguishing": dist, "total": total,
             "distinguishing_sum": d_sum, "total_sum": t_sum,
             "max_queue_len": max(obs["qmax"].values()), "max_busy": max(obs["bmax"].values()),
             "queue_values_seen": {str(i): sorted(v) for i, v in obs["q"].items()},
             "busy_values_seen": {str(i): sorted(v) for i, v in obs["b"].items()}}
        results.append(r)
        print(f"{name:14s} n={n:2d} distinguishing {d_sum:4d}/{t_sum:4d} "
              f"(QL=k {dist['QueueLen=k']}/{total['QueueLen=k']}, QL>=11 {dist['QueueLen>=11']}/{n}, "
              f"QNE {dist['QueueNonEmpty']}/{n}, BC=k {dist['BusyCnt=k']}/{total['BusyCnt=k']}, SB {dist['ServerBusy']}/{n}) "
              f"max queue {r['max_queue_len']} max busy {r['max_busy']}", flush=True)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():   # merge: entries of configs run now replace earlier entries of the same name
        old = {r["config"]: r for r in json.loads(out.read_text())}
        old.update({r["config"]: r for r in results})
        results = [old[c] for c in all_configs() if c in old] + [r for c, r in old.items() if c not in all_configs()]
    out.write_text(json.dumps(results, indent=1))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
