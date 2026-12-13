"""Exercise counts of the merge line ML(B), read from the EG run (build rule 15:
derived from the trace, no auxiliary counters in the models).

Per seed and B, stepping <public>/models/eg/extended/ml_{B}_eg.simasm to T_end and reading the
rule name of the event just executed (event_rule(current_event)) with the state before and
after each step:
  blocking_A, blocking_B     Finish_A / Finish_B executions that set blocked_A / blocked_B
  both_blocked_starts        Start_3 executions whose pre-state has blocked_A = blocked_B = 1
                             (the order-sensitive instants)
  unblock_A, unblock_B       Unblock_A / Unblock_B executions whose guard held (state changed)
  unblock_noop               Unblock executions whose guard failed (the second unblock of a
                             both-blocked instant; must equal both_blocked_starts)
  batch_starts               Start_1 executions
  departures                 Finish_3 executions
  first_both_blocked_time    clock time of the first both-blocked Start_3 (the expected k of the
                             priority control is the boundary of that instant, build rule 14)

Usage: python scripts/ml_exercise_counts.py [--sizes 1,2,4] [--seeds 42-44] [--t-end 500]
                                       [--out results/extended/ml_exercise_counts.json]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
PUBLIC = ROOT

from simasm.parser.loader import load_file
from simasm.runtime.stepper import ASMStepper, StepperConfig

VARS = ["queue_count_1", "server_count_1", "queue_count_A", "server_count_A", "queue_count_B",
        "server_count_B", "queue_count_3", "server_count_3", "blocked_A", "blocked_B", "departure_count"]


def run(B, seed, t_end):
    path = PUBLIC / "models" / "eg" / "extended" / f"ml_{B}_eg.simasm"
    lp = load_file(str(path), seed=seed)
    st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name),
                    rule_evaluator=lp.rule_evaluator,
                    config=StepperConfig(time_var="sim_clocktime", end_time=t_end))

    def snap():
        s = st.current_state()
        return {v: s.get_var(v) for v in VARS}

    c = {"blocking_A": 0, "blocking_B": 0, "both_blocked_starts": 0, "unblock_A": 0, "unblock_B": 0,
         "unblock_noop": 0, "batch_starts": 0, "departures": 0, "first_both_blocked_time": None,
         "both_blocked_times": [], "alignment_states": 0}
    prev = snap()
    prev_t = st.current_state().get_var("sim_clocktime")
    while st.can_step():
        st.step()
        s = st.current_state()
        t = s.get_var("sim_clocktime")
        if t > prev_t:
            c["alignment_states"] += 1
            prev_t = t
        if t > t_end:
            break
        cur = snap()
        ev = s.get_var("current_event")
        rule = s.get_func("event_rule", (ev,)) if ev is not None else None
        if rule == "event_finish_a" and cur["blocked_A"] == 1 and prev["blocked_A"] == 0:
            c["blocking_A"] += 1
        elif rule == "event_finish_b" and cur["blocked_B"] == 1 and prev["blocked_B"] == 0:
            c["blocking_B"] += 1
        elif rule == "event_start_3":
            if prev["blocked_A"] == 1 and prev["blocked_B"] == 1:
                c["both_blocked_starts"] += 1
                c["both_blocked_times"].append(t)
                if c["first_both_blocked_time"] is None:
                    c["first_both_blocked_time"] = t
        elif rule == "event_unblock_a":
            if cur["blocked_A"] != prev["blocked_A"]:
                c["unblock_A"] += 1
            else:
                c["unblock_noop"] += 1
        elif rule == "event_unblock_b":
            if cur["blocked_B"] != prev["blocked_B"]:
                c["unblock_B"] += 1
            else:
                c["unblock_noop"] += 1
        elif rule == "event_start_1":
            c["batch_starts"] += 1
        elif rule == "event_finish_3":
            c["departures"] += 1
        prev = cur
    c["max_q3"] = None
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="1,2,4")
    ap.add_argument("--seeds", default="42-44")
    ap.add_argument("--t-end", type=float, default=500.0)
    ap.add_argument("--out", default=str(ROOT / "results" / "extended" / "ml_exercise_counts.json"))
    a = ap.parse_args()
    if "-" in a.seeds:
        lo, hi = a.seeds.split("-")
        seeds = list(range(int(lo), int(hi) + 1))
    else:
        seeds = [int(s) for s in a.seeds.split(",")]
    rows = []
    print(f"{'model':6s} {'seed':4s} {'blockA':>6s} {'blockB':>6s} {'both':>5s} {'unblA':>5s} {'unblB':>5s} "
          f"{'noop':>4s} {'batch':>5s} {'dep':>4s} {'align':>5s}  first_both_blocked_t")
    for B in [int(s) for s in a.sizes.split(",")]:
        zero = True
        for seed in seeds:
            c = run(B, seed, a.t_end)
            c.update({"B": B, "seed": seed})
            rows.append(c)
            zero = zero and c["both_blocked_starts"] == 0
            fb = f"{c['first_both_blocked_time']:.4f}" if c["first_both_blocked_time"] is not None else "-"
            print(f"ml_{B:<3d} {seed:4d} {c['blocking_A']:6d} {c['blocking_B']:6d} {c['both_blocked_starts']:5d} "
                  f"{c['unblock_A']:5d} {c['unblock_B']:5d} {c['unblock_noop']:4d} {c['batch_starts']:5d} "
                  f"{c['departures']:4d} {c['alignment_states']:5d}  {fb}", flush=True)
        if zero:
            print(f"ml_{B}: the both-blocked construct did NOT fire for any of the seeds {seeds}")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
