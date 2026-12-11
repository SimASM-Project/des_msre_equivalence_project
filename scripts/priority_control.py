"""The priority negative control on the merge line ML(2) (Section V-C, last row of the controls table).

The stated priority "A before B" (when a start at S3 frees one slot while A and B are both blocked,
A's held entity moves and B's stays) is swapped to "B before A" in ONE translation at a time, and the
perturbed translation is tested against the two other unperturbed translations and against its own
unperturbed translation (three pairs per perturbed formalism, nine configs):

  EG    edge priorities of Start_3 -> Unblock_A (1 -> 0) and Start_3 -> Unblock_B (0 -> 1) swapped,
        and the two edges swapped in the JSON order so insertion order agrees with the priority
  ACD   scan priorities of ReleaseA (0 -> 1) and ReleaseB (1 -> 0) swapped (lower number scanned first)
  DEVS  S3 addresses the freed slot to B before A: the held_A / held_B tests of the freeing
        transitions and of the slot_A / slot_B outputs are swapped

The perturbed JSONs are derived from ml_make_jsons.py in memory (B = 2) and converted with the
exported converters; the unperturbed JSONs, models and converters are not touched.

Prediction: the expected index k is the first alignment state whose previous
alignment state has Blocked_A = Blocked_B = 1 and whose boundary time is a completion at S3 (which
starts the next entity and frees one slot). Read from the unperturbed EG trace. The paper index is
the tester's boundary_k - 1. Expected verdict: NOT EQUIVALENT, label_mismatch, at k, the
same k for all nine configs of a seed (the first both-blocked instant does not depend on which
translation is perturbed).

Usage: python scripts/priority_control.py build
       python scripts/priority_control.py predict [--seeds 42-71]
       python scripts/priority_control.py run [--seeds 42-71] [--configs name,...] [--out DIR]
       python scripts/priority_control.py report [--out DIR]

Results and predictions are read from and written to results/controls_ml_priority unless --out is given.
"""
import os
import argparse
import copy
import difflib
import importlib.util
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
HERE = Path(__file__).resolve().parent
INPUT = ROOT / "input"
PUB = ROOT
MODELS = PUB / "models"
CFG = PUB / "configs" / "controls"
OUT = ROOT / "results" / "controls_ml_priority"
B = 2
T_END = 500.0
FORMS = ["eg", "acd", "devs"]
PAIR_DIR = {("eg", "acd"): "eg_acd", ("eg", "devs"): "eg_devs", ("acd", "devs"): "acd_devs"}
CTRL = "mlpriority"

from simasm.converter import convert_eg_from_json  # noqa: E402
from simasm.converter.acd import convert_acd_x_from_json  # noqa: E402
from simasm.converter.devs import convert_devs_from_json  # noqa: E402
from simasm.parser.loader import load_file  # noqa: E402
from simasm.runtime.stepper import ASMStepper, StepperConfig  # noqa: E402
from simasm.verification.run_verification import load_verification_spec, build_transition_system  # noqa: E402
from simasm.verification.run_verification_msre import run_single_seed_msre  # noqa: E402
from simasm.verification.msre import MacroStepRefinementVerifier  # noqa: E402


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wr(p, s):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and p.read_text(encoding="utf-8") == s:
        return          # unchanged: do not rewrite a file the tester may be reading
    p.write_text(s, encoding="utf-8", newline="\n")


def header(text):
    return ("// NEGATIVE CONTROL (R2-B2 E19, priority on ML(2)): " + text + "\n"
            "// Derived from the ml_2 benchmark JSON by the change stated and converted with the same converter; nothing else differs.\n")


# ----------------------------------------------------------------------------- perturbed JSONs
def perturb_eg(j):
    j = copy.deepcopy(j)
    j["model_name"] = f"ml_{B}_eg_priority"
    j["description"] += " (PRIORITY CONTROL: Unblock_B before Unblock_A)"
    edges = j["scheduling_edges"]
    ia = next(i for i, e in enumerate(edges) if e["from"] == "Start_3" and e["to"] == "Unblock_A")
    ib = next(i for i, e in enumerate(edges) if e["from"] == "Start_3" and e["to"] == "Unblock_B")
    assert ib == ia + 1 and edges[ia]["priority"] == 1 and edges[ib]["priority"] == 0
    ea, eb = edges[ia], edges[ib]
    ea["priority"], eb["priority"] = 0, 1
    ea["description"] = "Edge priority 0 (CONTROL, swapped): A's held entity moves only if the slot is still free (vertex guard)"
    eb["description"] = "Edge priority 1 (CONTROL, swapped): B's held entity moves first"
    edges[ia], edges[ib] = eb, ea          # JSON order agrees with the priority, as in the benchmark
    for v in j["vertices"]:
        if v["name"] in ("Unblock_A", "Unblock_B"):
            v["description"] = v["description"].replace("the slot freed by Start_3",
                                                        "the slot freed by Start_3 (CONTROL: B before A)")
    return j


def perturb_acd(j):
    j = copy.deepcopy(j)
    j["model_name"] = f"ml_{B}_acd_priority"
    j["description"] += " (PRIORITY CONTROL: ReleaseB scanned before ReleaseA)"
    acts = j["activities"]
    ra = next(a for a in acts if a["name"] == "ReleaseA")
    rb = next(a for a in acts if a["name"] == "ReleaseB")
    assert ra["priority"] == 0 and rb["priority"] == 1
    ra["priority"], rb["priority"] = 1, 0
    ra["description"] += " (CONTROL: scan priority 1, after ReleaseB)"
    rb["description"] += " (CONTROL: scan priority 0, before ReleaseA)"
    # the list order is left alone: the converter sorts the scan by priority, and keeping the
    # declaration order confines the code change to the scanning rule
    return j


def perturb_devs(j):
    j = copy.deepcopy(j)
    j["model_name"] = f"ml_{B}_devs_priority"
    j["description"] += " (PRIORITY CONTROL: S3 addresses the freed slot to B before A)"
    s3 = next(a for a in j["atomic_models"] if a["name"] == "S3")
    s3["description"] = s3["description"].replace("addresses it to A (slot_A) if held_A else to B (slot_B)",
                                                  "addresses it to B (slot_B) if held_B else to A (slot_A) (CONTROL: swapped)")
    it = s3["internal_transitions"]
    ta = next(t for t in it if t.get("condition") == "queue_len > 0 and held_A == 1")
    tb = next(t for t in it if t.get("condition") == "queue_len > 0 and held_A == 0 and held_B == 1")
    assert "held_A := 0" in ta["state_change"] and "held_B := 0" in tb["state_change"]
    ta["condition"] = "queue_len > 0 and held_B == 0 and held_A == 1"
    tb["condition"] = "queue_len > 0 and held_B == 1"
    ia, ib = it.index(ta), it.index(tb)
    it[ia], it[ib] = tb, ta                # B's branch first in the elseif chain
    of = s3["output_function"]
    oa = next(o for o in of if o["output_port"] == "slot_A")
    ob = next(o for o in of if o["output_port"] == "slot_B")
    assert oa["condition"] == "held_A == 1" and ob["condition"] == "held_A == 0 and held_B == 1"
    oa["condition"] = "held_B == 0 and held_A == 1"
    ob["condition"] = "held_B == 1"
    ia, ib = of.index(oa), of.index(ob)
    of[ia], of[ib] = ob, oa
    return j


PERTURB = {"eg": perturb_eg, "acd": perturb_acd, "devs": perturb_devs}
WHAT = {
    "eg": "edge priorities of Start_3 -> Unblock_A (now 0) and Start_3 -> Unblock_B (now 1) swapped, edge order likewise; benchmark: Unblock_A first",
    "acd": "scan priorities of ReleaseA (now 1) and ReleaseB (now 0) swapped; benchmark: ReleaseA scanned first",
    "devs": "S3 addresses the freed slot to B before A (held_B tested before held_A in the freeing transitions and the slot outputs); benchmark: A before B",
}


def convert(f, json_path):
    if f == "eg":
        return convert_eg_from_json(str(json_path))
    if f == "acd":
        return convert_acd_x_from_json(str(json_path))
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "m.simasm"
        convert_devs_from_json(str(json_path), str(out))
        return out.read_text(encoding="utf-8")


def strip_header(code):
    """Drop the converter's banner (model name, timestamp) so two conversions can be diffed."""
    lines = code.split("\n")
    i = 0
    while i < len(lines) and (lines[i].startswith("//") or lines[i].strip() == ""):
        i += 1
    return lines[i:]


# ----------------------------------------------------------------------------- build
def build():
    maker = load_module("ml_make_jsons", HERE / "ml_make_jsons.py")
    base = {"eg": maker.eg_json(B), "acd": maker.acd_json(B, "reserved"), "devs": maker.devs_json(B)}
    # the in-memory base JSON must be the committed one (the unperturbed models were generated from it)
    for f in FORMS:
        committed = json.loads((INPUT / "extended" / f"ml_B{B}_{f}.json").read_text(encoding="utf-8"))
        assert committed == base[f], f"ml_make_jsons.py no longer reproduces {f}/ml_B{B}_{f}.json"
    model_paths = {}
    for f in FORMS:
        pj = PERTURB[f](base[f])
        jp = INPUT / "controls" / f"ml_B{B}_{f}_priority.json"
        wr(jp, json.dumps(pj, indent=2) + "\n")
        code = convert(f, jp)
        mp = MODELS / f / "controls" / f"ml_{B}_{f}_priority.simasm"
        wr(mp, header(WHAT[f]) + code)
        model_paths[f] = mp
        # show what changed against the committed unperturbed model (banner lines excluded)
        unp = strip_header((MODELS / f / "extended" / f"ml_{B}_{f}.simasm").read_text(encoding="utf-8"))
        per = strip_header(code)
        diff = [ln for ln in difflib.unified_diff(unp, per, lineterm="", n=0) if ln[:1] in "+-" and ln[:3] not in ("+++", "---")]
        print(f"\n== {f.upper()} perturbed model {mp}\n   {len(diff)} changed lines vs models/{f}/extended/ml_{B}_{f}.simasm:")
        for ln in diff:
            print("   " + ln)
        assert diff, f"{f}: perturbation produced no code change"

    # configs
    mk = load_module("ml_make_configs", HERE / "ml_make_configs.py")
    n = 0
    for pf in FORMS:
        others = [f for f in FORMS if f != pf]
        for of in others:
            a_, b_ = (pf, of) if FORMS.index(pf) < FORMS.index(of) else (of, pf)
            pair = PAIR_DIR[(a_, b_)]
            imports = {a_: None, b_: None}
            for f in (a_, b_):
                imports[f] = (f"../../models/{f}/controls/ml_{B}_{f}_priority.simasm" if f == pf
                              else f"../../models/{f}/extended/ml_{B}_{f}.simasm")
            name = f"control_{CTRL}_{pf}_{pair}"
            c = config_text(mk, name, f"{pf.upper()} perturbed, vs {of.upper()}",
                            [(a_.upper(), imports[a_], a_.upper()), (b_.upper(), imports[b_], b_.upper())])
            wr(CFG / f"{name}.simasm", c)
            n += 1
        # same-formalism pair: unperturbed X vs perturbed XP, the labels of X duplicated for XP (as b1_controls.py)
        P = pf.upper()
        name = f"control_{CTRL}_{pf}_{pf}_{pf}"
        c = config_text(mk, name, f"{P} perturbed, vs unperturbed {P}",
                        [(P, f"../../models/{pf}/extended/ml_{B}_{pf}.simasm", P),
                         (P + "P", f"../../models/{pf}/controls/ml_{B}_{pf}_priority.simasm", P)])
        wr(CFG / f"{name}.simasm", c)
        n += 1
    print(f"\nmodels: 3, configs: {n} -> {CFG}")


def config_text(mk, name, what, models):
    """models: [(alias, import path, formalism key for the label dialect)], two entries."""
    (A, pa, fa), (Bn, pb, fb) = models
    la, lb = mk.label_defs(fa), mk.label_defs(fb)
    assert [x for x, _ in la] == [x for x, _ in lb]
    lines = [f"// MSRE negative control (R2-B2 E19), priority on ml_{B}: {what}",
             "// Generated by scripts/priority_control.py", "",
             f"verification {name}:", "", "    models:",
             f'        import {A} from "{pa}"', f'        import {Bn} from "{pb}"',
             "    endmodels", "", "    seed: 42", "", "    labels:"]
    for (n_, ea), (_, eb) in zip(la, lb):
        lines.append(f'        label {n_} for {A}: "{ea}"')
        lines.append(f'        label {n_} for {Bn}: "{eb}"')
    lines += ["    endlabels", "", "    observables:"]
    for n_, _ in la:
        lines += [f"        observable {n_}:", f"            {A} -> {n_}", f"            {Bn} -> {n_}", "        endobservable"]
    lines += ["    endobservables", "", "    check:", "        type: macro_step_refinement",
              f"        run_length: {T_END}", "        timeout: 60", "    endcheck", "", "    output:",
              '        format: "json"', f'        file_path: "../../results/controls/{name}_results.json"',
              "        include_counterexample: true", "    endoutput", "", "endverification", ""]
    return "\n".join(lines)


# ----------------------------------------------------------------------------- predict
VARS = ["queue_count_1", "server_count_1", "queue_count_A", "server_count_A", "queue_count_B", "server_count_B",
        "queue_count_3", "server_count_3", "blocked_A", "blocked_B", "departure_count"]


def eg_trace(path, seed):
    """Step the unperturbed EG model to T_END.

    Returns (align_times, align_states, steps): align_times[k] is the clock time of alignment
    state k (paper index; state 0 is the initial state), align_states[k] the end-of-instant
    state at that time as a dict, steps a list of (time, rule name, pre, post) per ASM step."""
    lp = load_file(str(path), seed=seed)
    st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name), rule_evaluator=lp.rule_evaluator,
                    config=StepperConfig(time_var="sim_clocktime", end_time=T_END))

    def snap():
        s = st.current_state()
        return {v: int(s.get_var(v)) for v in VARS}

    align_times, align_states, steps = [], [], []
    prev_t = st.current_state().get_var("sim_clocktime")
    prev = snap()
    while st.can_step():
        st.step()
        s = st.current_state()
        t = s.get_var("sim_clocktime")
        if t > prev_t:
            align_times.append(prev_t)
            align_states.append(prev)
            prev_t = t
        cur = snap()
        ev = s.get_var("current_event")
        rule = s.get_func("event_rule", (ev,)) if ev is not None else None
        steps.append((t, rule, prev, cur))
        prev = cur
    align_times.append(prev_t)
    align_states.append(prev)
    return align_times, align_states, steps


def predict_seed(seed):
    at, states, steps = eg_trace(MODELS / "eg" / "extended" / f"ml_{B}_eg.simasm", seed)
    # the timed event opening the instant at time t: the first step whose clock equals t
    first_rule = {}
    for t, rule, pre, post in steps:
        first_rule.setdefault(t, rule)
    # rule 14: first k whose previous alignment state has both blocked and whose time is an S3 completion
    k14 = None
    for k in range(1, len(at)):
        prv = states[k - 1]
        if prv["blocked_A"] == 1 and prv["blocked_B"] == 1 and first_rule.get(at[k]) == "event_finish_3":
            k14 = k
            break
    # cross-check and exercise count: Start_3 executions whose pre-state has both blocked (results/extended/ml_exercise_counts.json)
    both_times = [t for t, rule, pre, post in steps if rule == "event_start_3" and pre["blocked_A"] == 1 and pre["blocked_B"] == 1]
    k_start3 = sum(1 for x in at if x < both_times[0] - 1e-12) if both_times else None
    assert k14 == k_start3, (seed, k14, k_start3)
    # at the S3 completion of that instant the departure counter increments and the busy flag of S3 drops
    if k14 is not None:
        fin = [s for s in steps if s[0] == at[k14] and s[1] == "event_finish_3"]
        assert fin and fin[0][3]["departure_count"] == fin[0][2]["departure_count"] + 1 and fin[0][3]["server_count_3"] == 0
    return {"k": k14, "reason": "label_mismatch", "t": at[k14] if k14 is not None else None,
            "prev_state": states[k14 - 1] if k14 is not None else None,
            "state": states[k14] if k14 is not None else None,
            "both_blocked_starts": len(both_times), "alignment_states": len(at)}


def predict(seeds):
    pred = {}
    for seed in seeds:
        p = predict_seed(seed)
        pred[seed] = p
        print(f"seed {seed}: k={p['k']} t={p['t']:.4f} both-blocked S3 starts={p['both_blocked_starts']} "
              f"alignment states={p['alignment_states']}  prev Q3={p['prev_state']['queue_count_3']} bA={p['prev_state']['blocked_A']} "
              f"bB={p['prev_state']['blocked_B']} -> Q3={p['state']['queue_count_3']} bA={p['state']['blocked_A']} bB={p['state']['blocked_B']}",
              flush=True)
    # cross-check against results/extended/ml_exercise_counts.json where available
    xc = ROOT / "results" / "extended" / "ml_exercise_counts.json"
    if xc.exists():
        for row in json.loads(xc.read_text()):
            if row["B"] == B and row["seed"] in pred:
                p = pred[row["seed"]]
                ok = row["both_blocked_starts"] == p["both_blocked_starts"] and abs(row["first_both_blocked_time"] - p["t"]) < 1e-9
                print(f"cross-check seed {row['seed']} vs ml_exercise_counts.json: both_blocked_starts {row['both_blocked_starts']} "
                      f"first time {row['first_both_blocked_time']:.4f}: {'OK' if ok else 'MISMATCH'}")
                assert ok
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "predictions.json").write_text(json.dumps(
        {"model": f"ml_{B}", "rule": "first alignment state k with Blocked_A = Blocked_B = 1 at state k-1 and the timed event of "
                                     "the instant at time k an S3 completion (event_finish_3); paper k = boundary_k - 1",
         "per_seed": pred}, indent=1))
    print("wrote", OUT / "predictions.json")


# ----------------------------------------------------------------------------- run
def run(seeds, only=None):
    OUT.mkdir(parents=True, exist_ok=True)
    pred = json.loads((OUT / "predictions.json").read_text())["per_seed"] if (OUT / "predictions.json").exists() else {}
    for cfg in sorted(CFG.glob(f"control_{CTRL}_*.simasm")):
        if only and cfg.stem not in only:
            continue
        out = OUT / f"{cfg.stem}.json"
        res = json.loads(out.read_text()) if out.exists() else {"config": cfg.name, "per_seed": []}
        done = {r["seed"] for r in res["per_seed"]}
        spec = load_verification_spec(str(cfg))
        for seed in seeds:
            if seed in done:
                continue
            t0 = time.time()
            r = run_single_seed_msre(spec, cfg.parent, seed, T_END)
            f = r.get("failure")
            e = {"seed": seed, "is_equivalent": r["is_equivalent"], "K": r["boundaries_checked"],
                 "steps_a": r["total_steps_a"], "steps_b": r["total_steps_b"], "elapsed_sec": round(time.time() - t0, 1)}
            if f:
                e.update({"boundary_k": f["boundary_k"], "paper_k": f["boundary_k"] - 1, "reason": f["reason"],
                          "t_a": f["sim_time_a"], "t_b": f["sim_time_b"]})
            pk = pred.get(str(seed), {}).get("k")
            e["predicted_k"] = pk
            e["match"] = (not e["is_equivalent"]) and e.get("paper_k") == pk and e.get("reason") == "label_mismatch"
            res["per_seed"].append(e)
            out.write_text(json.dumps(res, indent=1, default=str))
            verdict = "EQ" if e["is_equivalent"] else f"NOT EQ k={e['paper_k']} {e['reason']}"
            print(f"{cfg.stem} seed {seed}: {verdict} (predicted {pk}, {'match' if e['match'] else 'DEVIATION'}) K={e['K']} ({e['elapsed_sec']}s)", flush=True)
            if not e["match"]:
                diagnose(cfg, seed, pk)


def diagnose(cfg, seed, predicted_k):
    """Re-run the pair keeping the label sets of the failure and print the EG trace around the predicted k."""
    spec = load_verification_spec(str(cfg))
    systems = {}
    for mi in spec.models:
        labels = [l for l in spec.labels if l.model == mi.name]
        systems[mi.name] = build_transition_system(str(cfg.parent / mi.path), mi.name, labels, seed, T_END)
    names = list(systems)
    r = MacroStepRefinementVerifier(systems[names[0]], systems[names[1]]).verify(seed=seed)
    print(f"  DIAGNOSIS {cfg.stem} seed {seed}: equivalent={r.is_equivalent} K={r.boundaries_checked}")
    if r.failure:
        la, lb = set(r.failure.label_a), set(r.failure.label_b)
        print(f"    boundary_k={r.failure.boundary_k} (paper k={r.failure.boundary_k - 1}) reason={r.failure.reason} "
              f"t_a={r.failure.sim_time_a} t_b={r.failure.sim_time_b}")
        print(f"    only in {names[0]}: {sorted(str(x) for x in la - lb)}")
        print(f"    only in {names[1]}: {sorted(str(x) for x in lb - la)}")
    if predicted_k is not None:
        at, states, steps = eg_trace(MODELS / "eg" / "extended" / f"ml_{B}_eg.simasm", seed)
        lo, hi = max(0, predicted_k - 2), min(len(at) - 1, predicted_k + 1)
        print(f"    unperturbed EG alignment states {lo}..{hi} (predicted k={predicted_k}):")
        for k in range(lo, hi + 1):
            s = states[k]
            print(f"      [{k}] t={at[k]:.4f} Q1 QA QB Q3 = {s['queue_count_1']} {s['queue_count_A']} {s['queue_count_B']} {s['queue_count_3']} "
                  f"busy S1 A B S3 = {s['server_count_1']} {s['server_count_A']} {s['server_count_B']} {s['server_count_3']} "
                  f"blocked A B = {s['blocked_A']} {s['blocked_B']} dep={s['departure_count']}")
        print(f"    EG steps of the instant t={at[predicted_k]:.4f}:")
        for t, rule, pre, post in steps:
            if abs(t - at[predicted_k]) < 1e-12:
                print(f"      {rule}: Q3 {pre['queue_count_3']}->{post['queue_count_3']} bA {pre['blocked_A']}->{post['blocked_A']} "
                      f"bB {pre['blocked_B']}->{post['blocked_B']} S3 {pre['server_count_3']}->{post['server_count_3']}")


# ----------------------------------------------------------------------------- report
def report():
    pred = json.loads((OUT / "predictions.json").read_text())["per_seed"]
    rows = []
    by_seed = {}     # seed -> set of observed k over all configs
    print(f"{'perturbed':9s} {'pair':9s} seeds  NOT EQ  k min/mean/max            reasons            predicted=observed")
    for cfg in sorted(OUT.glob(f"control_{CTRL}_*.json")):
        res = json.loads(cfg.read_text())
        parts = cfg.stem.split("_")          # control, mlpriority, pf, pair...
        pf, pair = parts[2], "_".join(parts[3:])
        ps = res["per_seed"]
        n = len(ps)
        neq = [e for e in ps if not e["is_equivalent"]]
        ks = [e["paper_k"] for e in neq]
        reasons = sorted({e["reason"] for e in neq})
        match = sum(1 for e in ps if (not e["is_equivalent"]) and e["paper_k"] == pred[str(e["seed"])]["k"] and e["reason"] == "label_mismatch")
        for e in ps:
            by_seed.setdefault(e["seed"], set()).add(e.get("paper_k"))
        stats = (min(ks), round(statistics.mean(ks), 1), max(ks)) if ks else None
        rows.append({"perturbed": pf, "pair": pair, "seeds": n, "not_equivalent": len(neq), "k_min_mean_max": stats,
                     "reasons": reasons, "predicted_eq_observed": match,
                     "deviations": [e for e in ps if e["is_equivalent"] or e["paper_k"] != pred[str(e["seed"])]["k"] or e["reason"] != "label_mismatch"]})
        print(f"{pf:9s} {pair:9s} {n:5d}  {len(neq):6d}  {str(stats):24s} {str(reasons):18s} {match}/{n}")
    consistent = {s: len(v) == 1 for s, v in by_seed.items()}
    ks = [pred[s]["k"] for s in pred]
    ex = [pred[s]["both_blocked_starts"] for s in pred]
    print(f"\npredicted k over seeds: min/mean/max {min(ks)}/{statistics.mean(ks):.1f}/{max(ks)}; "
          f"both-blocked S3 starts per seed min/mean/max {min(ex)}/{statistics.mean(ex):.1f}/{max(ex)}, total {sum(ex)}")
    print(f"observed k identical across all nine configs: {sum(consistent.values())}/{len(consistent)} seeds")
    dev = [(r['perturbed'], r['pair'], d) for r in rows for d in r["deviations"]]
    if dev:
        print(f"\nDEVIATIONS ({len(dev)}):")
        for pf, pair, d in dev:
            print(f"  {pf} {pair} seed {d['seed']}: {d}")
    else:
        print("no deviations")
    (OUT / "summary.json").write_text(json.dumps({"rows": rows, "k_identical_across_configs": consistent,
                                                 "predicted_k": {s: pred[s]["k"] for s in pred},
                                                 "both_blocked_starts": {s: pred[s]["both_blocked_starts"] for s in pred}},
                                                indent=1, default=str))
    print("wrote", OUT / "summary.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "predict", "run", "report"])
    ap.add_argument("--seeds", default="42-71")
    ap.add_argument("--configs", default=None)
    ap.add_argument("--out", default=None, help="results directory (default: results/controls_ml_priority)")
    a = ap.parse_args()
    if a.out:
        OUT = Path(a.out)
    lo, hi = (int(x) for x in a.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
    if a.cmd == "build":
        build()
    elif a.cmd == "predict":
        predict(seeds)
    elif a.cmd == "run":
        run(seeds, set(a.configs.split(",")) if a.configs else None)
    else:
        report()
