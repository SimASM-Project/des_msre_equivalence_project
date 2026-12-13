"""Distribution of main-rule applications per macro-step (EG and ACD side).

Runs the MSRE verifier for the eg_acd pair of the given configurations and
prints the histogram of applications per macro-step on each side, with the
mean. Backs Finding 3's sentence (tandem n = 1: 401 macro-steps of four
applications, one of three, 401 of two; n = 5: 401, 1602, 399).

Usage: python scripts/c5_macro_step_histogram.py [seed] [config ...]
       default configs: tandem_1 tandem_5 feedback_1 feedback_5
"""
import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package

from simasm.verification.run_verification import load_verification_spec
from simasm.verification.run_verification_msre import build_transition_system
from simasm.verification.msre import MacroStepRefinementVerifier

MSE = ROOT
SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 42
NAMES = sys.argv[2:] or ["tandem_1", "tandem_5", "feedback_1", "feedback_5"]

for name in NAMES:
    topo = name.rsplit("_", 1)[0]
    cfg = MSE / "configs" / "eg_acd" / topo / f"{name}_eg_acd_msre.simasm"
    spec = load_verification_spec(str(cfg))
    ts = {}
    for mi in spec.models:
        labels = [l for l in spec.labels if l.model == mi.name]
        ts[mi.name] = build_transition_system(str(cfg.parent / mi.path), mi.name, labels, SEED, 500.0)
    a, b = list(ts)
    r = MacroStepRefinementVerifier(ts[a], ts[b]).verify(seed=SEED)
    K = len(r.step_profile)
    eg = collections.Counter(p[0] for p in r.step_profile)
    acd = collections.Counter(p[1] for p in r.step_profile)
    print(f"{name}: K={K} ACD {dict(sorted(acd.items()))} mean={sum(p[1] for p in r.step_profile)/K:.4f} | "
          f"EG {dict(sorted(eg.items()))} mean={sum(p[0] for p in r.step_profile)/K:.4f}")
