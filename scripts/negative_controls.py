"""Negative controls of Section V-C: build perturbed models and configs, predict the first divergence
from the unperturbed run alone, run the MSRE tester, and report.

Six controls on tandem_2 (feedback_2 for routing), one formalism perturbed each, tested
against the two other formalisms and against its own unperturbed translation (3 pairs):

  initial   EG   queue_count_1 := 1 at initialization            -> NOT EQ, label, k = 0
  capacity  EG   station 2 has 3 servers instead of 5             -> NOT EQ, label, k = first alignment state with 4 in service at station 2
  streams   DEVS stream names service_1 and service_2 swapped     -> NOT EQ, time, k = first finish_1 time that differs
  routing   ACD  feedback probability 0.55 instead of 0.5         -> NOT EQ, label, k = alignment state of the first completion with 0.5 <= u < 0.55
  priority  EG   start_2 scheduled before start_1 in finish_1     -> EQUIVALENT (intra-instant order)
  lifo      ACD  jobs taken from the tail of Q_1 and Q_2          -> EQUIVALENT (discipline unobserved)

Index convention: the tester's boundary_k equals the paper's alignment-state index k plus one.

Usage: python scripts/negative_controls.py build      # write the variants and their configs
       python scripts/negative_controls.py predict [--seeds 42-71]
       python scripts/negative_controls.py run [--seeds 42-71] [--configs name,...] [--out DIR]
       python scripts/negative_controls.py report [--out DIR]

Results and predictions are read from and written to results/controls unless --out is given.
"""
import os
import argparse
import json
import random
import re
import statistics
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
PUB = ROOT
MODELS = PUB / "models"
CFG = PUB / "configs" / "controls"
OUT = ROOT / "results" / "controls"
T_END = 500.0
IAT, IST, CAP = 1.25, 1.0, 5

from simasm.parser.loader import load_file  # noqa: E402
from simasm.runtime.stepper import ASMStepper, StepperConfig  # noqa: E402
from simasm.verification.run_verification import load_verification_spec  # noqa: E402
from simasm.verification.run_verification_msre import run_single_seed_msre  # noqa: E402

# control -> (perturbed formalism, topology, variant file name)
CONTROLS = {
    "initial": ("eg", "tandem", "tandem_2_eg_initial.simasm"),
    "capacity": ("eg", "tandem", "tandem_2_eg_capacity.simasm"),
    "streams": ("devs", "tandem", "tandem_2_devs_streams.simasm"),
    "routing": ("acd", "feedback", "feedback_2_acd_routing.simasm"),
    "priority": ("eg", "tandem", "tandem_2_eg_priority.simasm"),
    "lifo": ("acd", "tandem", "tandem_2_acd_lifo.simasm"),
    # the two scope controls again at high load (mean interarrival 0.25, utilization 0.8 per server),
    # where ties and multi-entity queues are frequent; base models are the *_highload variants
    "priorityhl": ("eg", "tandem", "tandem_2_eg_highload_priority.simasm"),
    "lifohl": ("acd", "tandem", "tandem_2_acd_highload_lifo.simasm"),
}
HIGHLOAD = {"priorityhl", "lifohl"}
IAT_HL = 0.25
FORMS = ["eg", "acd", "devs"]
PAIR_DIR = {("eg", "acd"): "eg_acd", ("eg", "devs"): "eg_devs", ("acd", "devs"): "acd_devs"}


def rd(p):
    return Path(p).read_text(encoding="utf-8")


def wr(p, s):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and p.read_text(encoding="utf-8") == s:
        return          # unchanged: do not rewrite a file the tester may be reading
    p.write_text(s, encoding="utf-8", newline="\n")


def header(text):
    return "// NEGATIVE CONTROL (R2-B1): " + text + "\n// Derived from the benchmark model below by the change stated; nothing else differs.\n"


# ----------------------------------------------------------------------------- build
def build():
    # EG tandem_2 variants
    src = rd(MODELS / "eg/tandem/tandem_2_eg.simasm")
    blk1 = re.search(r"    if queue_count_1 > 0 and server_count_1 < service_capacity then\n(?:.*\n)*?    endif\n", src).group(0)
    blk2 = re.search(r"    if server_count_2 < service_capacity then\n(?:.*\n)*?    endif\n", src).group(0)
    assert src.count(blk1) == 1 and src.count(blk2) == 1
    prio = src.replace(blk1 + "\n" + blk2, blk2 + "\n" + blk1)
    assert prio != src
    wr(MODELS / "eg/controls/tandem_2_eg_priority.simasm", header("in event_finish_1, start_2 is scheduled before start_1 (benchmark: start_1 first)") + prio)

    assert src.count("    queue_count_1 := 0\n") == 1
    init = src.replace("    queue_count_1 := 0\n", "    queue_count_1 := 1\n")
    wr(MODELS / "eg/controls/tandem_2_eg_initial.simasm", header("one entity waits in queue 1 in the initial state (benchmark: empty)") + init)

    cap = src.replace("const service_capacity: Nat  // Number of servers per station\n",
                      "const service_capacity: Nat  // Number of servers per station\nconst service_capacity_2: Nat  // Number of servers at station 2 (control)\n")
    assert cap != src
    for old in ("    if server_count_2 < service_capacity then\n", "    if queue_count_2 > 0 and server_count_2 < service_capacity then\n"):
        assert cap.count(old) == 1, old
        cap = cap.replace(old, old.replace("service_capacity", "service_capacity_2"))
    assert cap.count("    service_capacity := 5\n") == 1
    cap = cap.replace("    service_capacity := 5\n", "    service_capacity := 5\n    service_capacity_2 := 3\n")
    wr(MODELS / "eg/controls/tandem_2_eg_capacity.simasm", header("station 2 has 3 servers (benchmark: 5); station 1 unchanged") + cap)

    # DEVS tandem_2 stream swap
    d = rd(MODELS / "devs/tandem/tandem_2_devs.simasm")
    assert d.count('as "service_1"') == 1 and d.count('as "service_2"') == 1
    sw = d.replace('as "service_1"', 'as "__X__"').replace('as "service_2"', 'as "service_1"').replace('as "__X__"', 'as "service_2"')
    wr(MODELS / "devs/controls/tandem_2_devs_streams.simasm", header("stream names of the two service-time variables swapped (station 1 draws from \"service_2\", station 2 from \"service_1\")") + sw)

    # ACD feedback_2 routing
    a = rd(MODELS / "acd/feedback/feedback_2_acd.simasm")
    assert a.count("    feedback_prob := 0.5\n") == 1
    wr(MODELS / "acd/controls/feedback_2_acd_routing.simasm", header("feedback probability 0.55 (benchmark: 0.5)") + a.replace("    feedback_prob := 0.5\n", "    feedback_prob := 0.55\n"))

    # ACD tandem_2 LIFO
    t = rd(MODELS / "acd/tandem/tandem_2_acd.simasm")
    lifo = t
    for i in (1, 2):
        old = f"    let job_token = lib.pop(tokens(Q_{i}))\n"
        assert lifo.count(old) == 1, old
        lifo = lifo.replace(old, f"    let job_token = lib.last(tokens(Q_{i}))\n    lib.remove(tokens(Q_{i}), job_token)\n")
    wr(MODELS / "acd/controls/tandem_2_acd_lifo.simasm", header("Serve_1 and Serve_2 take the job token from the tail of the queue (LIFO; benchmark: head, FIFO)") + lifo)

    # high-load bases (all three formalisms) and the two scope controls on them
    hl = {}
    for f in FORMS:
        b = rd(MODELS / f"{f}/tandem/tandem_2_{f}.simasm")
        assert b.count("    iat_mean := 1.25\n") == 1, f
        hl[f] = b.replace("    iat_mean := 1.25\n", f"    iat_mean := {IAT_HL}\n")
        wr(MODELS / f"{f}/controls/tandem_2_{f}_highload.simasm",
           header(f"load variant, mean interarrival {IAT_HL} (benchmark: 1.25), utilization 0.8 per server; base for the priority and LIFO controls at high load") + hl[f])
    p2 = hl["eg"].replace(blk1 + "\n" + blk2, blk2 + "\n" + blk1)
    assert p2 != hl["eg"]
    wr(MODELS / "eg/controls/tandem_2_eg_highload_priority.simasm", header("high-load base with start_2 scheduled before start_1 in event_finish_1") + p2)
    l2 = hl["acd"]
    for i in (1, 2):
        old_ = f"    let job_token = lib.pop(tokens(Q_{i}))\n"
        assert l2.count(old_) == 1
        l2 = l2.replace(old_, f"    let job_token = lib.last(tokens(Q_{i}))\n    lib.remove(tokens(Q_{i}), job_token)\n")
    wr(MODELS / "acd/controls/tandem_2_acd_highload_lifo.simasm", header("high-load base with LIFO job selection at both stations") + l2)

    # configs
    def base_path(f, topo, ctrl=""):
        if ctrl in HIGHLOAD:
            return f"../../models/{f}/controls/tandem_2_{f}_highload.simasm"
        return f"../../models/{f}/{topo}/{topo}_2_{f}.simasm"

    def ctrl_path(f, fname):
        return f"../../models/{f}/controls/{fname}"

    n = 0
    for ctrl, (pf, topo, fname) in CONTROLS.items():
        others = [f for f in FORMS if f != pf]
        for of in others:
            a_, b_ = (pf, of) if FORMS.index(pf) < FORMS.index(of) else (of, pf)
            pair = PAIR_DIR[(a_, b_)]
            pub = PUB / "configs" / pair / topo / f"{topo}_2_{pair}_msre.simasm"
            c = rd(pub)
            old_imp = f'import {pf.upper()} from "../../../models/{pf}/{topo}/{topo}_2_{pf}.simasm"'
            assert old_imp in c, (ctrl, old_imp)
            c = c.replace(old_imp, f'import {pf.upper()} from "{ctrl_path(pf, fname)}"')
            old_o = f'import {of.upper()} from "../../../models/{of}/{topo}/{topo}_2_{of}.simasm"'
            assert old_o in c
            c = c.replace(old_o, f'import {of.upper()} from "{base_path(of, topo, ctrl)}"')
            c = finish_cfg(c, f"control_{ctrl}_{pair}", f"{ctrl}: {pf.upper()} perturbed, vs {of.upper()}")
            wr(CFG / f"control_{ctrl}_{pair}.simasm", c)
            n += 1
        # same-formalism pair: perturbed (XP) vs unperturbed (X), labels of X duplicated for XP
        of = others[0]
        a_, b_ = (pf, of) if FORMS.index(pf) < FORMS.index(of) else (of, pf)
        pair = PAIR_DIR[(a_, b_)]
        c = rd(PUB / "configs" / pair / topo / f"{topo}_2_{pair}_msre.simasm")
        P, O = pf.upper(), of.upper()
        c = c.replace(f'import {P} from "../../../models/{pf}/{topo}/{topo}_2_{pf}.simasm"', f'import {P} from "{base_path(pf, topo, ctrl)}"')
        c = c.replace(f'import {O} from "../../../models/{of}/{topo}/{topo}_2_{of}.simasm"', f'import {P}P from "{ctrl_path(pf, fname)}"')
        lines = []
        for ln in c.split("\n"):
            m = re.match(rf"(\s*label \w+ for ){P}(: .*)$", ln)
            if m:
                lines.append(ln)
                lines.append(m.group(1) + P + "P" + m.group(2))
                continue
            if re.match(rf"\s*label \w+ for {O}:", ln):
                continue
            m = re.match(rf"(\s*){O}( -> \w+)$", ln)
            if m:
                lines.append(m.group(1) + P + "P" + m.group(2))
                continue
            lines.append(ln)
        c = finish_cfg("\n".join(lines), f"control_{ctrl}_{pf}_{pf}", f"{ctrl}: {P} perturbed, vs unperturbed {P}")
        wr(CFG / f"control_{ctrl}_{pf}_{pf}.simasm", c)
        n += 1
    print("variants: 11, configs:", n, "->", CFG)


def finish_cfg(c, name, what):
    c = re.sub(r"^// MSRE Verification: .*$", f"// MSRE negative control (R2-B1), {what}", c, count=1, flags=re.M)
    c = re.sub(r"^verification \w+:", f"verification {name}:", c, count=1, flags=re.M)
    c = c.replace("run_length: 100.0", "run_length: 500.0")
    c = re.sub(r'file_path: ".*"', f'file_path: "../../results/controls/{name}_results.json"', c)
    return c


# ----------------------------------------------------------------------------- predict
def stream(seed, name):
    """Independent generator of the named stream, as the runtime seeds it.

    The runtime derives the seed as base_seed + crc32(stream_name) mod 10000
    (parser/loader.py line 83), but the parser hands over the name mangled:
    transformer.py lines 463 and 467 take str(LiteralTerm)[1:-1], which turns
    "arrivals" into "iteral('arrivals'" (T18, 2026-09-27). The seed is still a
    deterministic function of the declared name, so the paper's statement holds;
    the predictor must use the same string to reproduce the draws."""
    mangled = f"iteral('{name}'"
    return random.Random(seed + (zlib.crc32(mangled.encode()) & 0xffffffff) % 10000)


def eg_trace(path, seed):
    """Step the EG model; return alignment times and per-step count deltas."""
    lp = load_file(str(path), seed=seed)
    st = ASMStepper(state=lp.state, main_rule=lp.rules.get(lp.main_rule_name), rule_evaluator=lp.rule_evaluator,
                    config=StepperConfig(time_var="sim_clocktime", end_time=T_END))
    names = ["queue_count_1", "server_count_1", "queue_count_2", "server_count_2"]

    def snap():
        s = st.current_state()
        return tuple(int(s.get_var(v)) for v in names)

    align_times, steps = [], []   # steps: (time, pre, post)
    prev_t = st.current_state().get_var("sim_clocktime")
    prev = snap()
    while st.can_step():
        st.step()
        t = st.current_state().get_var("sim_clocktime")
        if t > prev_t:
            align_times.append(prev_t)
            prev_t = t
        cur = snap()
        steps.append((t, prev, cur))
        prev = cur
    align_times.append(prev_t)
    return align_times, steps


def k_of_time(align_times, t):
    """Paper index of the alignment state at time t (number of alignment times below t)."""
    return sum(1 for x in align_times if x < t - 1e-12)


def predict(seeds):
    pred = {c: {} for c in CONTROLS}
    for seed in seeds:
        at, steps = eg_trace(MODELS / "eg/tandem/tandem_2_eg.simasm", seed)
        # initial
        pred["initial"][seed] = {"k": 0, "reason": "label_mismatch"}
        # capacity: first alignment state with 4 in service at station 2
        j, k_cap = 0, None
        prev_t = at[0]
        # walk alignment states with the state at the end of each instant
        end_state = {}
        for t, pre, post in steps:
            end_state[t] = post
        for idx, ta in enumerate(at):
            if end_state.get(ta, (0, 0, 0, 0))[3] >= 4:
                k_cap = idx
                break
        pred["capacity"][seed] = {"k": k_cap, "reason": "label_mismatch"}
        # streams: arrivals a_i, service_1 draws s_i, service_2 draws s'_i
        arr, s1, s2 = stream(seed, "arrivals"), stream(seed, "service_1"), stream(seed, "service_2")
        a = 0.0
        t_star = float("inf")
        for i in range(1, 200):
            a += arr.expovariate(1 / IAT)
            if a >= t_star:
                break
            cand = a + min(s1.expovariate(1 / IST), s2.expovariate(1 / IST))
            t_star = min(t_star, cand)
        assert abs(at[1] - stream(seed, "arrivals").expovariate(1 / IAT)) < 1e-9, "first arrival check"
        pred["streams"][seed] = {"k": k_of_time(at, t_star), "reason": "time_divergence", "t": t_star}
        # priority: instants where finish_1 schedules both starts, in the unperturbed run
        ties = sum(1 for t, pre, post in steps if post[1] == pre[1] - 1 and post[2] == pre[2] + 1 and pre[0] > 0 and pre[3] < CAP)
        pred["priority"][seed] = {"k": None, "reason": "equivalent", "exercised_instants": ties}
        # lifo: starts that took a job from a queue holding at least two
        multi = sum(1 for t, pre, post in steps
                    if (post[0] == pre[0] - 1 and pre[0] >= 2) or (post[2] == pre[2] - 1 and pre[2] >= 2))
        pred["lifo"][seed] = {"k": None, "reason": "equivalent", "exercised_starts": multi}
        # high-load scope controls: exercised counts from the high-load EG base
        at_h, steps_h = eg_trace(MODELS / "eg/controls/tandem_2_eg_highload.simasm", seed)
        ties_h = sum(1 for t, pre, post in steps_h if post[1] == pre[1] - 1 and post[2] == pre[2] + 1 and pre[0] > 0 and pre[3] < CAP)
        multi_h = sum(1 for t, pre, post in steps_h
                      if (post[0] == pre[0] - 1 and pre[0] >= 2) or (post[2] == pre[2] - 1 and pre[2] >= 2))
        pred["priorityhl"][seed] = {"k": None, "reason": "equivalent", "exercised_instants": ties_h}
        pred["lifohl"][seed] = {"k": None, "reason": "equivalent", "exercised_starts": multi_h}
        # routing: feedback_2 EG run, m-th completion at station 2 uses the m-th "feedback" draw
        at_f, steps_f = eg_trace(MODELS / "eg/feedback/feedback_2_eg.simasm", seed)
        fb = stream(seed, "feedback")
        m, k_r, t_r, u_r = 0, None, None, None
        for t, pre, post in steps_f:
            if post[3] == pre[3] - 1:      # finish_2
                m += 1
                u = fb.uniform(0.0, 1.0)
                if 0.5 <= u < 0.55:
                    k_r, t_r, u_r = k_of_time(at_f, t), t, u
                    break
        pred["routing"][seed] = {"k": k_r, "reason": "label_mismatch", "t": t_r, "u": u_r, "completion": m}
        print(f"seed {seed}: capacity k={k_cap} streams k={pred['streams'][seed]['k']} routing k={k_r} (completion {m}, u={u_r}) "
              f"priority ties={ties} lifo multi-starts={multi} | high load ties={ties_h} multi-starts={multi_h}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "predictions.json").write_text(json.dumps(pred, indent=1))
    print("wrote", OUT / "predictions.json")


# ----------------------------------------------------------------------------- run
def run(seeds, only=None):
    OUT.mkdir(parents=True, exist_ok=True)
    for cfg in sorted(CFG.glob("control_*.simasm")):
        if cfg.stem.split("_")[1] not in CONTROLS:
            continue  # merge-line controls belong to priority_control.py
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
            e = {"seed": seed, "is_equivalent": r["is_equivalent"], "K": r["boundaries_checked"], "elapsed_sec": round(time.time() - t0, 1)}
            if f:
                e.update({"boundary_k": f["boundary_k"], "paper_k": f["boundary_k"] - 1, "reason": f["reason"],
                          "t_a": f["sim_time_a"], "t_b": f["sim_time_b"]})
            res["per_seed"].append(e)
            out.write_text(json.dumps(res, indent=1, default=str))
            print(f"{cfg.stem} seed {seed}: {'EQ' if e['is_equivalent'] else 'NOT EQ k=' + str(e['paper_k']) + ' ' + e['reason']} ({e['elapsed_sec']}s)", flush=True)


# ----------------------------------------------------------------------------- report
def report():
    pred = json.loads((OUT / "predictions.json").read_text())
    rows = []
    for cfg in sorted(OUT.glob("control_*.json")):
        res = json.loads(cfg.read_text())
        ctrl = cfg.stem.split("_")[1]
        pair = "_".join(cfg.stem.split("_")[2:])
        if ctrl not in CONTROLS:
            continue  # merge-line controls belong to priority_control.py
        ps = res["per_seed"]
        n = len(ps)
        neq = [e for e in ps if not e["is_equivalent"]]
        ks = [e["paper_k"] for e in neq]
        reasons = sorted({e["reason"] for e in neq})
        match = sum(1 for e in ps if pred[ctrl][str(e["seed"])]["k"] == (e.get("paper_k") if not e["is_equivalent"] else None))
        rows.append((ctrl, pair, n, len(neq), (min(ks), statistics.mean(ks), max(ks)) if ks else None, reasons, match))
        print(f"{ctrl:9s} {pair:10s} seeds {n:2d}  NOT EQ {len(neq):2d}  k min/mean/max {rows[-1][4]}  reasons {reasons}  predicted=observed {match}/{n}")
    ex = {c: [pred[c][s].get("exercised_instants", pred[c][s].get("exercised_starts")) for s in pred[c]] for c in ("priority", "lifo", "priorityhl", "lifohl")}
    for c, v in ex.items():
        print(f"{c}: exercised per seed min/mean/max {min(v)}/{statistics.mean(v)}/{max(v)}, total {sum(v)}")
    (OUT / "summary.json").write_text(json.dumps({"rows": rows, "exercised": ex}, indent=1, default=str))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "predict", "run", "report"])
    ap.add_argument("--seeds", default="42-71")
    ap.add_argument("--configs", default=None)
    ap.add_argument("--out", default=None, help="results directory (default: results/controls)")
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
