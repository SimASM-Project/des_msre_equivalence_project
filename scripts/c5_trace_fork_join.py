"""Per-application trace of the fork-join n = 1 ACD model.

Shows that the Fork and Join activities have zero duration: their BTO events
execute in the same macro-step as the event that started them, each costing a
BTO execution, a productive scan pass and a fixpoint pass (six extra
applications per entity, hence Avg = 3 + 6/(n + 1)).

Usage: python scripts/c5_trace_fork_join.py [n_apps] [seed] [n]
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package

from simasm.parser.loader import load_file
from simasm.runtime.stepper import ASMStepper, StepperConfig

N_APPS = int(sys.argv[1]) if len(sys.argv) > 1 else 26
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 42
N = int(sys.argv[3]) if len(sys.argv) > 3 else 1
path = ROOT / "models" / "acd" / "fork_join" / f"fork_join_{N}_acd.simasm"
queues = re.findall(r"^const (\w+): Queue", path.read_text(), re.M)
lp = load_file(str(path), seed=SEED)
st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name),
                rule_evaluator=lp.rule_evaluator,
                config=StepperConfig(time_var="sim_clocktime", end_time=500.0))
print("queues:", queues)
print("app | t | phase | started | |FEL| | FEL times | markings")
for i in range(N_APPS):
    s = st.current_state()
    fel = s.get_var("future_event_list")
    times = sorted(s.get_func("bto_scheduled_time", (e,)) for e in fel)
    m = [s.get_func("marking", (s.get_var(q),)) for q in queues]
    print(f"{i:3d} | {s.get_var('sim_clocktime'):.4f} | {s.get_var('current_phase'):5s} | "
          f"{str(s.get_var('activity_started')):5s} | {len(fel)} | {[round(x, 3) for x in times]} | {m}")
    st.step()
