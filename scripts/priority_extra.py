"""Three more variants of the merge line ML(2), each tested against one
unperturbed translation over seeds 42 to 71 (T_end 500). Reuses scripts/priority_control.py
(converter wrapper, config text, rule-14 predictions in results/controls_ml_priority/predictions.json,
diagnosis). Paper index k = tester boundary_k - 1.

  literalguard   ACD generated with ml_make_jsons.py --acd-guard literal (release guard
                 marking(Q3) < buffer_capacity, no reserved_3 counter), vs the unperturbed EG.
                 Expected NOT EQUIVALENT, label_mismatch, at the predicted k
                 (both releases fire in the same scan, B is unblocked as well as A).
  priovsinsert   EG with the JSON edge Start_3 -> Unblock_B listed BEFORE Start_3 -> Unblock_A
                 (insertion order favours B) but the priorities unchanged (Unblock_A 1, Unblock_B 0),
                 vs the unperturbed ACD. Expected EQUIVALENT in every run: the two-key FEL sort
                 (time, -priority) overrides the insertion order, so the edge priority is load-bearing.
  prioonly       EG with the JSON edge order unchanged (Unblock_A first) and the priorities swapped
                 (Unblock_A 0, Unblock_B 1), vs the unperturbed ACD. Expected NOT EQUIVALENT at the
                 predicted k in every run (priority overrides insertion order the other way).

Usage: python scripts/priority_extra.py build
       python scripts/priority_extra.py run [--seeds 42-71] [--variants name,...] [--out DIR]
       python scripts/priority_extra.py report [--out DIR]

Results and predictions are read from and written to results/controls_ml_priority unless --out is
given. Run "priority_control.py predict" with the same --out first, since the predictions are shared.
"""
import argparse
import copy
import difflib
import json
import re
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import priority_control as base  # noqa: E402
from priority_control import (B, CFG, FORMS, INPUT, MODELS, OUT, PUB, T_END, convert, config_text,  # noqa: E402
                                    diagnose, load_module, strip_header, wr)
from simasm.verification.run_verification import load_verification_spec  # noqa: E402
from simasm.verification.run_verification_msre import run_single_seed_msre  # noqa: E402

# variant -> (formalism of the variant, model file stem, other (unperturbed) formalism, expected verdict)
VARIANTS = {
    "literalguard": ("acd", f"ml_{B}_acd_literalguard", "eg", "not_equivalent"),
    "priovsinsert": ("eg", f"ml_{B}_eg_prio_vs_insert", "acd", "equivalent"),
    "prioonly": ("eg", f"ml_{B}_eg_prio_only", "acd", "not_equivalent"),
}
WHAT = {
    "literalguard": "ACD release guard marking(Q3) < buffer_capacity without the reserved_3 counter (ml_make_jsons.py --acd-guard literal); benchmark: marking(Q3) + reserved_3 < buffer_capacity",
    "priovsinsert": "JSON edge Start_3 -> Unblock_B listed before Start_3 -> Unblock_A (insertion order favours B), priorities unchanged (Unblock_A 1, Unblock_B 0); benchmark: Unblock_A listed first",
    "prioonly": "edge priorities swapped (Unblock_A 0, Unblock_B 1), JSON edge order unchanged (Unblock_A listed first); benchmark: Unblock_A priority 1, Unblock_B 0",
}


def header(text):
    return ("// NEGATIVE CONTROL (R2-B2 E19 follow-up, ML(2)): " + text + "\n"
            "// Derived from the ml_2 benchmark JSON by the change stated and converted with the same converter; nothing else differs.\n")


def unblock_edges(j):
    edges = j["scheduling_edges"]
    ia = next(i for i, e in enumerate(edges) if e["from"] == "Start_3" and e["to"] == "Unblock_A")
    ib = next(i for i, e in enumerate(edges) if e["from"] == "Start_3" and e["to"] == "Unblock_B")
    assert ib == ia + 1 and edges[ia]["priority"] == 1 and edges[ib]["priority"] == 0
    return edges, ia, ib


def eg_prio_vs_insert(j):
    j = copy.deepcopy(j)
    j["model_name"] = f"ml_{B}_eg_prio_vs_insert"
    j["description"] += " (CONTROL: Unblock_B edge listed first, priorities unchanged)"
    edges, ia, ib = unblock_edges(j)
    edges[ia]["description"] = "Edge priority 1: A's held entity moves first (CONTROL: listed after Unblock_B, the priority must override the insertion order)"
    edges[ib]["description"] = "Edge priority 0: B's held entity moves only if the slot is still free (CONTROL: listed before Unblock_A)"
    edges[ia], edges[ib] = edges[ib], edges[ia]
    return j


def eg_prio_only(j):
    j = copy.deepcopy(j)
    j["model_name"] = f"ml_{B}_eg_prio_only"
    j["description"] += " (CONTROL: priorities swapped, edge order unchanged)"
    edges, ia, ib = unblock_edges(j)
    edges[ia]["priority"], edges[ib]["priority"] = 0, 1
    edges[ia]["description"] = "Edge priority 0 (CONTROL, swapped; still listed first): A's held entity moves only if the slot is still free (vertex guard)"
    edges[ib]["description"] = "Edge priority 1 (CONTROL, swapped; still listed second): B's held entity moves first"
    return j


def build():
    maker = load_module("ml_make_jsons", HERE / "ml_make_jsons.py")
    eg = maker.eg_json(B)
    assert eg == json.loads((INPUT / "extended" / f"ml_B{B}_eg.json").read_text(encoding="utf-8"))
    jsons = {"literalguard": maker.acd_json(B, "literal"), "priovsinsert": eg_prio_vs_insert(eg), "prioonly": eg_prio_only(eg)}
    jsons["literalguard"]["model_name"] = f"ml_{B}_acd_literalguard"
    jsons["literalguard"]["description"] += " (CONTROL: literal release guard, no reserved_3 counter)"
    for v, (f, stem, of, _) in VARIANTS.items():
        jp = INPUT / "controls" / f"ml_B{B}_{stem[len(f'ml_{B}_'):]}.json"
        wr(jp, json.dumps(jsons[v], indent=2) + "\n")
        code = convert(f, jp)
        mp = MODELS / f / "controls" / f"{stem}.simasm"
        wr(mp, header(WHAT[v]) + code)
        unp = strip_header((MODELS / f / "extended" / f"ml_{B}_{f}.simasm").read_text(encoding="utf-8"))
        diff = [ln for ln in difflib.unified_diff(unp, strip_header(code), lineterm="", n=0)
                if ln[:1] in "+-" and ln[:3] not in ("+++", "---")]
        print(f"\n== {v}: {mp}\n   {len(diff)} changed lines vs models/{f}/extended/ml_{B}_{f}.simasm:")
        for ln in diff:
            print("   " + ln)
        assert diff
        if f == "eg":
            check_eg_code(v, code)
        # config: the variant vs the unperturbed other formalism, pair order eg before acd
        mk = load_module("ml_make_configs", HERE / "ml_make_configs.py")
        a_, b_ = ("eg", "acd")
        imp = {f: f"../../models/{f}/controls/{stem}.simasm", of: f"../../models/{of}/extended/ml_{B}_{of}.simasm"}
        name = f"control_mlextra_{v}_eg_acd"
        c = config_text(mk, name, f"{v}: {f.upper()} variant, vs unperturbed {of.upper()}",
                        [(a_.upper(), imp[a_], a_.upper()), (b_.upper(), imp[b_], b_.upper())])
        wr(CFG / f"{name}.simasm", c)
        print(f"   config {CFG / (name + '.simasm')}")


def check_eg_code(v, code):
    """Confirm the order of the two Unblock scheduling blocks in event_start_3 and their ranks."""
    body = re.search(r"rule event_start_3\(\) =\n(.*?)\nendrule", code, re.S).group(1)
    order = re.findall(r'event_rule\(scheduled_(unblock_[ab])\)', body)
    rank = {m.group(1): int(m.group(2)) for m in re.finditer(r"event_priority_rank\(scheduled_(unblock_[ab])\) := (-?\d+)", body)}
    print(f"   event_start_3 scheduling order {order}, event_priority_rank {rank}")
    if v == "priovsinsert":
        assert order == ["unblock_b", "unblock_a"] and rank == {"unblock_a": -1, "unblock_b": 0}, (order, rank)
    elif v == "prioonly":
        assert order == ["unblock_a", "unblock_b"] and rank == {"unblock_a": 0, "unblock_b": -1}, (order, rank)


def run(seeds, only=None):
    OUT.mkdir(parents=True, exist_ok=True)
    pred = json.loads((OUT / "predictions.json").read_text())["per_seed"]
    for v, (f, stem, of, expected) in VARIANTS.items():
        if only and v not in only:
            continue
        cfg = CFG / f"control_mlextra_{v}_eg_acd.simasm"
        out = OUT / f"{cfg.stem}.json"
        res = json.loads(out.read_text()) if out.exists() else {"config": cfg.name, "expected": expected, "per_seed": []}
        done = {r["seed"] for r in res["per_seed"]}
        spec = load_verification_spec(str(cfg))
        for seed in seeds:
            if seed in done:
                continue
            t0 = time.time()
            r = run_single_seed_msre(spec, cfg.parent, seed, T_END)
            fl = r.get("failure")
            e = {"seed": seed, "is_equivalent": r["is_equivalent"], "K": r["boundaries_checked"],
                 "steps_a": r["total_steps_a"], "steps_b": r["total_steps_b"], "elapsed_sec": round(time.time() - t0, 1)}
            if fl:
                e.update({"boundary_k": fl["boundary_k"], "paper_k": fl["boundary_k"] - 1, "reason": fl["reason"],
                          "t_a": fl["sim_time_a"], "t_b": fl["sim_time_b"]})
            pk = pred[str(seed)]["k"]
            e["predicted_k"] = pk if expected == "not_equivalent" else None
            e["match"] = (e["is_equivalent"] if expected == "equivalent"
                          else (not e["is_equivalent"]) and e.get("paper_k") == pk and e.get("reason") == "label_mismatch")
            res["per_seed"].append(e)
            out.write_text(json.dumps(res, indent=1, default=str))
            verdict = "EQ" if e["is_equivalent"] else f"NOT EQ k={e['paper_k']} {e['reason']}"
            print(f"{cfg.stem} seed {seed}: {verdict} (expected {expected}, predicted k {e['predicted_k']}, "
                  f"{'match' if e['match'] else 'DEVIATION'}) K={e['K']} ({e['elapsed_sec']}s)", flush=True)
            if not e["match"]:
                diagnose(cfg, seed, pk)


def report():
    pred = json.loads((OUT / "predictions.json").read_text())["per_seed"]
    rows = []
    print(f"{'variant':13s} {'pair':7s} seeds  EQ  NOT EQ  k min/mean/max            reasons            expected       matches")
    for v, (f, stem, of, expected) in VARIANTS.items():
        p = OUT / f"control_mlextra_{v}_eg_acd.json"
        if not p.exists():
            continue
        ps = json.loads(p.read_text())["per_seed"]
        neq = [e for e in ps if not e["is_equivalent"]]
        ks = [e["paper_k"] for e in neq]
        reasons = sorted({e["reason"] for e in neq})
        stats = (min(ks), round(statistics.mean(ks), 1), max(ks)) if ks else None
        matches = sum(1 for e in ps if e["match"])
        pred_eq_obs = sum(1 for e in neq if e["paper_k"] == pred[str(e["seed"])]["k"])
        rows.append({"variant": v, "formalism": f, "vs": of, "expected": expected, "seeds": len(ps), "equivalent": len(ps) - len(neq),
                     "not_equivalent": len(neq), "k_min_mean_max": stats, "reasons": reasons,
                     "predicted_eq_observed": pred_eq_obs, "matches": matches,
                     "deviations": [e for e in ps if not e["match"]]})
        print(f"{v:13s} {f + '_' + of:7s} {len(ps):5d} {len(ps) - len(neq):3d}  {len(neq):6d}  {str(stats):24s} {str(reasons):18s} "
              f"{expected:14s} {matches}/{len(ps)}" + (f" (predicted=observed {pred_eq_obs}/{len(neq)})" if neq else ""))
    dev = [(r["variant"], d) for r in rows for d in r["deviations"]]
    if dev:
        print(f"\nDEVIATIONS ({len(dev)}):")
        for v, d in dev:
            print(f"  {v} seed {d['seed']}: {d}")
    else:
        print("no deviations")
    (OUT / "summary_extra.json").write_text(json.dumps(rows, indent=1, default=str))
    print("wrote", OUT / "summary_extra.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "run", "report"])
    ap.add_argument("--seeds", default="42-71")
    ap.add_argument("--variants", default=None)
    ap.add_argument("--out", default=None, help="results directory (default: results/controls_ml_priority)")
    a = ap.parse_args()
    if a.out:
        OUT = Path(a.out)
    lo, hi = (int(x) for x in a.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
    if a.cmd == "build":
        build()
    elif a.cmd == "run":
        run(seeds, set(a.variants.split(",")) if a.variants else None)
    else:
        report()
