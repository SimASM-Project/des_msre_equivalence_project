"""Mix of ACD macro-steps by number of main-rule applications (Table 12, Finding 3).

Runs the ACD model of each configuration on its own, from seed SEED to the
horizon 500, and cuts the run at its alignment states as in Definition 1. An
alignment state is a state in which the model is about to advance the clock.
A macro-step is the run between two consecutive alignment states, and its
length is the number of main-rule applications it takes. The applications
before the first alignment state (the three at time 0) and the applications
after the last one are not part of any macro-step and are not counted.

For each model the script prints the number of macro-steps K, the number that
take two, three, and four applications, and the average. With the default
arguments it prints the six rows of Table 12. Tandem n = 1 gives 401 of four
and 401 of two, tandem n = 5 gives 401 of four, 1,601 of three, and 399 of two.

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


def macro_step_lengths(path, seed):
    """Applications per macro-step between consecutive alignment states."""
    loaded = load_file(str(path), seed=seed)
    stepper = ASMStepper(
        state=loaded.state,
        main_rule=loaded.rules.get(loaded.main_rule_name),
        rule_evaluator=loaded.rule_evaluator,
        config=StepperConfig(time_var="sim_clocktime", end_time=END_TIME),
    )
    variables = loaded.state._variables
    lengths, current = [], None          # None until the first alignment state
    while stepper.can_step():
        stepper.step()
        if current is not None:
            current += 1
        if variables.get("current_phase") == "time":   # about to advance the clock
            if current is not None:
                lengths.append(current)
            current = 0
    return lengths


print(f"seed {SEED}, horizon {END_TIME:g}")
print(f"{'model':<14}{'2':>8}{'3':>8}{'4':>8}{'K':>8}{'avg':>8}")
for name in NAMES:
    topo = name.rsplit("_", 1)[0]
    path = ROOT / "models" / "acd" / topo / f"{name}_acd.simasm"
    lengths = macro_step_lengths(path, SEED)
    mix = Counter(lengths)
    K = len(lengths)
    other = {k: v for k, v in mix.items() if k not in (2, 3, 4)}
    print(f"{name:<14}{mix[2]:>8,}{mix[3]:>8,}{mix[4]:>8,}{K:>8,}{sum(lengths) / K:>8.3f}"
          + (f"  other {dict(sorted(other.items()))}" if other else ""))
