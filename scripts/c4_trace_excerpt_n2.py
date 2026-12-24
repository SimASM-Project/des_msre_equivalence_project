"""Trace of the three translations over one job in the tandem n = 2 model (Table 11, Appendix C).

Runs the EG, ACD, and DEVS models of the two-station tandem from the same seed and cuts each run at
its alignment states (Definition 2): a state is an alignment state when the next main-rule
application advances the simulation time, or when the run ends. At every alignment state it reads
QueueLen_i and BusyCnt_i of both stations from each model's own variables and checks that the three
translations agree in time and labels over the whole run. It then prints, for the alignment states in
a time window, every main-rule application of each translation (numbered from the start of the run)
grouped by macro-step, and one row per alignment state with its time and labels.

Usage: python scripts/c4_trace_excerpt_n2.py [t_from] [t_to] [seed]
       default: the job of Fig. 3, alignment states from 1.3 to 3.085 (alpha_2 to alpha_5), seed 42
       python scripts/c4_trace_excerpt_n2.py --raw [n_apps] [seed]   per-application state dump
"""
import sys
from pathlib import Path

from simasm.parser.loader import load_file
from simasm.runtime.stepper import ASMStepper, StepperConfig

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
END = 500.0


def stepper(f, seed):
    lp = load_file(str(ROOT / "models" / f / "tandem" / f"tandem_2_{f}.simasm"), seed=seed)
    return ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name),
                      rule_evaluator=lp.rule_evaluator,
                      config=StepperConfig(time_var="sim_clocktime", end_time=END))


def observe(f, s):
    """(QueueLen_1, BusyCnt_1, QueueLen_2, BusyCnt_2) from each translation's own variables."""
    if f == "eg":
        return tuple(int(s.get_var(v)) for v in ("queue_count_1", "server_count_1", "queue_count_2", "server_count_2"))
    if f == "devs":
        return tuple(int(s.get_var(v)) for v in ("Server_1_queue_count", "Server_1_server_count",
                                                 "Server_2_queue_count", "Server_2_server_count"))
    m = lambda q: int(s.get_func("marking", (s.get_var(q),)))
    c = int(s.get_var("num_servers"))
    return (m("Q_1"), c - m("S_1"), m("Q_2"), c - m("S_2"))


EG_NAMES = {"event_arrive": "Arrive", "event_start_1": "Start_1", "event_start_2": "Start_2",
            "event_finish_1": "Finish_1", "event_finish_2": "Finish_2"}
ACD_RES = {"C": "Create", "S_1": "Serve_1", "S_2": "Serve_2"}
DEVS_NEXT = {"Generator": "Server_1", "Server_1": "Server_2", "Server_2": "Sink"}


def describe(f, before, after):
    """What one main-rule application did, from the states before and after it."""
    if f == "eg":
        ce = after.get_var("current_event")
        return EG_NAMES.get(str(after.get_func("event_rule", (ce,))), "?") if ce is not None else "?"
    if f == "devs":
        d = str(after.get_var("imminent_component"))
        if d == "Generator" or before.get_var(f"phase_{d}") == "busy":
            return f"{d}: job to {DEVS_NEXT.get(d, '?')}"
        return f"{d}: start service" if before.get_var(f"phase_{d}") == "starting" else f"{d}: ?"
    mb = {q: int(before.get_func("marking", (before.get_var(q),))) for q in ACD_RES}
    ma = {q: int(after.get_func("marking", (after.get_var(q),))) for q in ACD_RES}
    phase = before.get_var("current_phase")
    if phase == "time":
        return "BTO: " + next((ACD_RES[q] for q in mb if ma[q] > mb[q]), "?") + " ends"
    if phase == "scan":
        if str(after.get_var("activity_started")) == "True":
            return "start " + next((ACD_RES[q] for q in mb if ma[q] < mb[q]), "?")
        return "fixpoint"
    return "init"


def trace(f, seed):
    """[(tau, observation, [(application number, action), ...] of the macro-step ending here)]."""
    st = stepper(f, seed)
    out, apps, n = [], [], 0
    s = st.current_state()
    while True:
        t, obs = float(s.get_var("sim_clocktime")), observe(f, s)
        if not st.can_step():
            out.append((t, obs, apps))
            return out
        snap = _snapshot(f, s)
        st.step()
        n += 1
        s = st.current_state()
        if float(s.get_var("sim_clocktime")) > t:     # the state before this application was an alignment state
            out.append((t, obs, apps))
            apps = []
        apps.append((n, describe(f, snap, s)))


class _Snap:
    """The few values of a state that describe() reads, frozen before the next application."""
    def __init__(self, vars_, funcs):
        self.v, self.fn = vars_, funcs

    def get_var(self, k):
        return self.v.get(k)

    def get_func(self, name, args):
        return self.fn[(name, args)]


def _snapshot(f, s):
    if f == "eg":
        return None
    if f == "devs":
        return _Snap({f"phase_{d}": s.get_var(f"phase_{d}") for d in DEVS_NEXT}, {})
    v = {q: s.get_var(q) for q in ACD_RES}
    v["current_phase"] = s.get_var("current_phase")
    return _Snap(v, {("marking", (v[q],)): s.get_func("marking", (v[q],)) for q in ACD_RES})


def raw(n_apps, seed):
    for f in ("eg", "acd", "devs"):
        st = stepper(f, seed)
        print(f"\n== {f.upper()} tandem_2: app | t | QueueLen_1 BusyCnt_1 QueueLen_2 BusyCnt_2 | action")
        s = st.current_state()
        print(f"  0 | {float(s.get_var('sim_clocktime')):.4f} | {observe(f, s)} |")
        for i in range(1, n_apps + 1):
            snap = _snapshot(f, s)
            st.step()
            s = st.current_state()
            print(f"{i:3d} | {float(s.get_var('sim_clocktime')):.4f} | {observe(f, s)} | {describe(f, snap, s)}")


def main():
    if sys.argv[1:2] == ["--raw"]:
        raw(int(sys.argv[2]) if len(sys.argv) > 2 else 30, int(sys.argv[3]) if len(sys.argv) > 3 else 42)
        return
    t_from = float(sys.argv[1]) if len(sys.argv) > 1 else 1.3
    t_to = float(sys.argv[2]) if len(sys.argv) > 2 else 3.085
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 42
    tr = {f: trace(f, seed) for f in ("eg", "devs", "acd")}
    n = {f: len(v) for f, v in tr.items()}
    if len(set(n.values())) != 1:
        sys.exit(f"different numbers of alignment states {n}")
    bad = [k for k in range(n["eg"]) if len({(round(tr[f][k][0], 9), tr[f][k][1]) for f in tr}) != 1]
    total = {f: sum(len(a) for _, _, a in tr[f]) for f in tr}
    print(f"seed {seed}, horizon {END:g}: {n['eg']} alignment states ({n['eg'] - 1} macro-steps) in each translation, "
          f"{len(bad)} with a different time or label")
    print(f"main-rule applications: EG {total['eg']}, DEVS {total['devs']}, ACD {total['acd']}")
    ks = [k for k in range(n["eg"]) if t_from <= tr["eg"][k][0] <= t_to]
    w = 30
    print(f"\n{'':22} {'EG':<{w}} {'DEVS':<{w}} {'ACD':<{w}} QueueLen_1 BusyCnt_1 QueueLen_2 BusyCnt_2")
    for i, k in enumerate(ks):
        if i:
            rows = max(len(tr[f][k][2]) for f in tr)
            for r in range(rows):
                cell = lambda f: (lambda a: f"{a[0]} {a[1]}" if a else "")(tr[f][k][2][r] if r < len(tr[f][k][2]) else None)
                print(f"{'':22} {cell('eg'):<{w}} {cell('devs'):<{w}} {cell('acd'):<{w}}")
        t, obs, _ = tr["eg"][k]
        print(f"{'alpha_' + str(k) + ', tau = ' + format(t, '.4f'):22} {'':<{3 * w + 2}} " + "  ".join(f"{x:>9}" for x in obs))


if __name__ == "__main__":
    main()
