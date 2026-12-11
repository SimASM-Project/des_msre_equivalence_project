"""Per-application trace of the tandem n = 2 models (EG, ACD, DEVS).

Prints one row per main-rule application with the state components that show
the execution mechanism, so that the three macro-steps of one job (arrival,
completion at station 1, departure from station 2) can be excerpted.

Usage: python scripts/c4_trace_excerpt_n2.py [n_apps] [seed]
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package

from simasm.parser.loader import load_file  # noqa: E402
from simasm.runtime.stepper import ASMStepper, StepperConfig  # noqa: E402

MODELS = ROOT / "models"
N_APPS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 42


def make(path):
    lp = load_file(str(path), seed=SEED)
    st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name),
                    rule_evaluator=lp.rule_evaluator,
                    config=StepperConfig(time_var="sim_clocktime", end_time=500.0))
    return lp, st


def trace_eg():
    lp, st = make(MODELS / "eg" / "tandem" / "tandem_2_eg.simasm")
    print("\n== EG tandem_2: app | t | |FEL| | FEL times | q1 s1 q2 s2 | current_event rule")
    for i in range(N_APPS + 1):
        s = st.current_state()
        fel = s.get_var("future_event_list")
        times = sorted(s.get_func("event_scheduled_time", (e,)) for e in fel)
        ce = s.get_var("current_event")
        rule = s.get_func("event_rule", (ce,)) if ce is not None and str(ce) != "undef" else "-"
        st8 = [s.get_var(v) for v in ("queue_count_1", "server_count_1", "queue_count_2", "server_count_2")]
        print(f"{i:3d} | {s.get_var('sim_clocktime'):.4f} | {len(fel)} | {[round(x, 4) for x in times]} | {st8} | {rule}")
        if i < N_APPS:
            st.step()


def trace_acd():
    lp, st = make(MODELS / "acd" / "tandem" / "tandem_2_acd.simasm")
    print("\n== ACD tandem_2: app | t | phase | started | |FEL| | FEL times | m(C) m(Q1) m(S1) m(Q2) m(S2) m(Jobs)")
    for i in range(N_APPS + 1):
        s = st.current_state()
        fel = s.get_var("future_event_list")
        times = sorted(s.get_func("bto_scheduled_time", (e,)) for e in fel)
        m = [s.get_func("marking", (s.get_var(q),)) for q in ("C", "Q_1", "S_1", "Q_2", "S_2", "Jobs")]
        print(f"{i:3d} | {s.get_var('sim_clocktime'):.4f} | {s.get_var('current_phase'):5s} | "
              f"{str(s.get_var('activity_started')):5s} | {len(fel)} | {[round(x, 4) for x in times]} | {m}")
        if i < N_APPS:
            st.step()


def trace_devs():
    lp, st = make(MODELS / "devs" / "tandem" / "tandem_2_devs.simasm")
    comps = ("Generator", "Server_1", "Server_2", "Sink")
    print("\n== DEVS tandem_2: app | t | imminent | phases | tn | q1 s1 q2 s2")
    for i in range(N_APPS + 1):
        s = st.current_state()
        ph = [s.get_var(f"phase_{c}") for c in comps]
        tn = [s.get_var(f"tn_{c}") for c in comps]
        tn = [round(x, 4) if x < 1e300 else "inf" for x in tn]
        st8 = [s.get_var(v) for v in ("Server_1_queue_count", "Server_1_server_count",
                                      "Server_2_queue_count", "Server_2_server_count")]
        print(f"{i:3d} | {s.get_var('sim_clocktime'):.4f} | {str(s.get_var('imminent_component')):9s} | {ph} | {tn} | {st8}")
        if i < N_APPS:
            st.step()


if __name__ == "__main__":
    trace_eg()
    trace_acd()
    trace_devs()
