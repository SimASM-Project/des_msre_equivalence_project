"""Mix of macro-steps by number of main-rule applications (Table 12, Finding 3).

Runs the EG, DEVS, and ACD models of each configuration, each on its own, from
seed SEED to the horizon 500, and cuts every run at its alignment states as in
Definition 1. An alignment state is a state in which the next application
advances the clock, or the last state of the run. A macro-step is the run
between two consecutive alignment states, and its length is the number of
main-rule applications it takes. The applications at time 0, before the first
alignment state, are not part of any macro-step. Each run ends with a macro-step
of one application, the one that passes the horizon, after which the run stops.

For each model and translation the script prints the number of macro-steps K,
which equals the tester's count and is the same in the three translations, the
number of macro-steps that take one, two, three, and four applications, any
others, and the average. With the default arguments it prints the 18 rows of
Table 12. Tandem n = 1 gives, in the ACD, 401 of four, 401 of two, and the
final one, K = 803, and in the EG and the DEVS, 401 of two and 402 of one.

Usage: python scripts/c5_macro_step_histogram.py [seed] [model ...]
       model is <topology>_<n>, e.g. tandem_5; default seed 42 and
       tandem_1 tandem_5 tandem_20 feedback_1 feedback_5 feedback_20
"""
import sys
from collections import Counter
from pathlib import Path

from simasm.parser.loader import load_file
from simasm.runtime.stepper import ASMStepper, StepperConfig

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
END_TIME = 500.0
SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 42
NAMES = sys.argv[2:] or ["tandem_1", "tandem_5", "tandem_20",
                         "feedback_1", "feedback_5", "feedback_20"]
FORMALISMS = ["eg", "devs", "acd"]


def macro_step_lengths(path, seed):
    """Applications per macro-step between consecutive alignment states."""
    loaded = load_file(str(path), seed=seed)
    stepper = ASMStepper(
        state=loaded.state,
        main_rule=loaded.rules.get(loaded.main_rule_name),
        rule_evaluator=loaded.rule_evaluator,
        config=StepperConfig(time_var="sim_clocktime", end_time=END_TIME),
    )
    state = loaded.state
    lengths, current = [], None          # None until the first alignment state
    while stepper.can_step():
        before = float(state.get_var("sim_clocktime"))
        stepper.step()
        if float(state.get_var("sim_clocktime")) > before:   # the state before this application was an alignment state
            if current is not None:
                lengths.append(current)
            current = 0
        if current is not None:
            current += 1
    if current:                          # the last state of the run is an alignment state too
        lengths.append(current)
    return lengths


print(f"seed {SEED}, horizon {END_TIME:g}")
print(f"{'model':<14}{'':<6}{'1':>8}{'2':>8}{'3':>8}{'4':>8}{'K':>8}{'avg':>8}")
for name in NAMES:
    topo = name.rsplit("_", 1)[0]
    ks = set()
    for f in FORMALISMS:
        lengths = macro_step_lengths(ROOT / "models" / f / topo / f"{name}_{f}.simasm", SEED)
        mix = Counter(lengths)
        K = len(lengths)
        ks.add(K)
        other = {k: v for k, v in mix.items() if k not in (1, 2, 3, 4)}
        print(f"{name if f == 'eg' else '':<14}{f.upper():<6}{mix[1]:>8,}{mix[2]:>8,}{mix[3]:>8,}{mix[4]:>8,}"
              f"{K:>8,}{sum(lengths) / K:>8.2f}" + (f"  other {dict(sorted(other.items()))}" if other else ""))
    if len(ks) != 1:
        print(f"  different K across translations: {sorted(ks)}")
