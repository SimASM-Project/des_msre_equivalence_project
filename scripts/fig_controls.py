"""Fig. 7 of the manuscript (fig:controls): the seven negative controls of Section V-C, one seed.

Seven panels in two rows. Panels (a) to (e) are the detection controls, with the expected index k marked.
Panels (f) and (g) are the scope controls at the higher load, labeled "no difference". Every quantity is
decoded from the label sets that the tester compares. The plotted window of (f) and (g) is chosen so that
the change takes effect in it, by the rule of negative_controls.py on the unperturbed EG run, and the
console line reports how often (6 and 17 times for seed 42).

Usage: python scripts/fig_controls.py [--seed 42] [--out results]
Needs the installed simasm package. Reads results/controls and results/controls_ml_priority.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

PUB = Path(__file__).resolve().parents[1]   # the repository root; simasm is the installed package
sys.path.insert(0, str(PUB / "scripts"))
from simasm.verification.run_verification import load_verification_spec, build_transition_system  # noqa: E402
import negative_controls as nc  # noqa: E402

CFG = PUB / "configs" / "controls"
T_END = 500.0
BASE, PERT, GRID, REF, INK, INK2 = "#2a78d6", "#eb6834", "#e6e5e1", "#9a9994", "#0b0b0b", "#52514e"


def trace(cfg_name, alias, model_rel, seed, kmax):
    spec = load_verification_spec(str(CFG / cfg_name))
    labels = [l for l in spec.labels if l.model == alias]
    ts = build_transition_system(str(CFG / model_rel), alias, labels, seed, T_END)
    out, k = [], 0
    prev_t, prev_lab = ts.sim_time, ts.current_label
    while ts.can_step() and k <= kmax:
        ts.step()
        if ts.sim_time > prev_t:
            out.append((k, prev_t, {getattr(l, "name", str(l)) for l in prev_lab}))
            k += 1
            prev_t = ts.sim_time
        prev_lab = ts.current_label
    return out


def count(labels, prefix):
    for l in labels:
        m = re.fullmatch(prefix + r"_eq_(\d+)", l)
        if m:
            return int(m.group(1))
        if re.fullmatch(prefix + r"_ge_11", l):
            return 11
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(PUB / "results"))
    a = ap.parse_args()
    s = str(a.seed)
    pred = json.load(open(PUB / "results" / "controls" / "predictions.json"))
    pred_ml = json.load(open(PUB / "results" / "controls_ml_priority" / "predictions.json"))["per_seed"]
    q1 = lambda l: count(l, "queue_1")
    b2 = lambda l: count(l, "server_2_count")
    occ = lambda l: count(l, "queue_1") + count(l, "server_1_count")
    blk = lambda l: int("blocked_2" in l)
    T, M, C = "../../models/eg/tandem/tandem_2_eg.simasm", "../../models/", "controls/"
    panels = []

    def add(title, ylab, f, base, pert, lo, hi, k=None, marks=None):
        b = trace(*base, a.seed, hi)
        p = trace(*pert, a.seed, hi)
        full_equal = all(x[1:] == y[1:] for x, y in zip(b, p))
        if k is not None:
            first = next((x[0] for x, y in zip(b, p) if x[1:] != y[1:]), None)
            assert first == k, (title, "first difference", first, "expected", k)
        else:
            assert full_equal, (title, "labels or times differ")
        val = (lambda r: r[1]) if f is None else (lambda r: f(r[2]))
        panels.append((title, ylab, [(r[0], val(r)) for r in b if r[0] >= lo], [(r[0], val(r)) for r in p if r[0] >= lo], k, marks))

    add("(a) Initial state (EG)", "$QueueLen_1$", q1, ("control_initial_eg_eg.simasm", "EG", T),
        ("control_initial_eg_eg.simasm", "EG", M + "eg/controls/tandem_2_eg_initial.simasm"), 0, 10, 0)
    k = pred["capacity"][s]["k"]
    add("(b) Capacity (EG)", "$BusyCnt_2$", b2, ("control_capacity_eg_eg.simasm", "EG", T),
        ("control_capacity_eg_eg.simasm", "EG", M + "eg/controls/tandem_2_eg_capacity.simasm"), max(0, k - 12), k + 8, k)
    k = pred["streams"][s]["k"]
    add("(c) Streams (DEVS)", r"time $\tau_k$", None, ("control_streams_eg_devs.simasm", "EG", T),
        ("control_streams_eg_devs.simasm", "DEVS", M + "devs/controls/tandem_2_devs_streams.simasm"), 0, 6, k)
    k = pred["routing"][s]["k"]
    add("(d) Routing (ACD)", "$Occupancy_1$", occ, ("control_routing_eg_acd.simasm", "EG", M + "eg/feedback/feedback_2_eg.simasm"),
        ("control_routing_eg_acd.simasm", "ACD", M + "acd/controls/feedback_2_acd_routing.simasm"), max(0, k - 12), k + 8, k)
    k = pred_ml[s]["k"]
    add("(e) Priority, merge line (EG)", "$Blocked_A$", blk, ("control_mlpriority_eg_eg_eg.simasm", "EG", M + "eg/extended/ml_2_eg.simasm"),
        ("control_mlpriority_eg_eg_eg.simasm", "EG", M + "eg/controls/ml_2_eg_priority.simasm"), max(0, k - 12), k + 8, k)

    # scope controls at the higher load: where does the change take effect (rule of negative_controls.predict)
    at, steps = nc.eg_trace(PUB / "models/eg/controls/tandem_2_eg_highload.simasm", a.seed)
    CAP = nc.CAP
    tie = sorted({nc.k_of_time(at, t) for t, pre, post in steps
                  if post[1] == pre[1] - 1 and post[2] == pre[2] + 1 and pre[0] > 0 and pre[3] < CAP})
    multi = sorted({nc.k_of_time(at, t) for t, pre, post in steps
                    if (post[0] == pre[0] - 1 and pre[0] >= 2) or (post[2] == pre[2] - 1 and pre[2] >= 2)})
    # first window of 30 alignment states after k = 100 in which the priority change takes effect 5 to 7 times
    LO = next(x for x in range(100, 4000, 10) if 5 <= sum(x <= t <= x + 30 for t in tie) <= 7)
    HI = LO + 30
    add("(f) Priority, tandem (EG)", "$QueueLen_1$", q1, ("control_priorityhl_eg_eg.simasm", "EG", M + "eg/controls/tandem_2_eg_highload.simasm"),
        ("control_priorityhl_eg_eg.simasm", "EG", M + "eg/controls/tandem_2_eg_highload_priority.simasm"), LO, HI, None, [x for x in tie if LO <= x <= HI])
    add("(g) Discipline (ACD)", "$QueueLen_1$", q1, ("control_lifohl_acd_acd.simasm", "ACD", M + "acd/controls/tandem_2_acd_highload.simasm"),
        ("control_lifohl_acd_acd.simasm", "ACD", M + "acd/controls/tandem_2_acd_highload_lifo.simasm"), LO, HI, None, [x for x in multi if LO <= x <= HI])

    plt.rcParams.update({
        "font.family": "serif", "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8,
        "xtick.labelsize": 8, "ytick.labelsize": 8, "legend.fontsize": 8,
        "axes.edgecolor": GRID, "axes.linewidth": 0.6, "xtick.color": INK2, "ytick.color": INK2,
        "axes.labelcolor": INK, "text.color": INK, "pdf.fonttype": 42,
    })
    fig, axes = plt.subplots(2, 4, figsize=(7.16, 3.05))
    axes = axes.ravel()
    for ax, (title, ylab, b, p, kd, marks) in zip(axes, panels):
        xb, yb = zip(*b)
        xp, yp = zip(*p)
        ax.step(xb, yb, where="post", color=BASE, lw=2, label="unperturbed", zorder=3)
        ax.step(xp, yp, where="post", color=PERT, lw=1.4, ls=(0, (3, 1.5)), label="perturbed", zorder=4)
        top = max(max(yb), max(yp))
        ax.set_ylim(top=top * 1.25 + 0.3)
        if kd is not None:
            ax.axvline(kd, color=REF, lw=0.8, ls="--", zorder=1, label="expected index $k$")
            ax.text(kd, 0.97, f" k = {kd}", transform=ax.get_xaxis_transform(), ha="left", va="top", fontsize=8,
                    color=INK2, bbox=dict(facecolor="white", edgecolor="none", pad=1.0), zorder=5)
        else:
            ax.text(0.5, 0.97, "no difference", transform=ax.transAxes, ha="center", va="top", fontsize=8,
                    color=INK2, bbox=dict(facecolor="white", edgecolor="none", pad=1.0), zorder=5)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
        ax.set_title(title, loc="left")
        ax.set_xlabel("alignment state $k$")
        ax.set_ylabel(ylab)
        ax.grid(True, color=GRID, lw=0.6)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    h = {}
    for ax in (axes[0],):
        for hh, ll in zip(*ax.get_legend_handles_labels()):
            h.setdefault(ll, hh)
    axes[7].axis("off")
    axes[7].legend(h.values(), h.keys(), frameon=False, loc="center left", bbox_to_anchor=(-0.15, 0.55), handlelength=2.2, labelspacing=0.9)
    fig.tight_layout(w_pad=0.8, h_pad=0.9)
    out = Path(a.out)
    fig.savefig(out / "fig_controls.pdf")
    fig.savefig(out / "fig_controls_preview.png", dpi=200)
    print("wrote", out / "fig_controls.pdf", "| k:", [p[4] for p in panels], "| marks:", [len(p[5]) if p[5] else 0 for p in panels],
          "| window:", LO, HI, "| per run:", len(tie), len(multi), "stored:", pred["priorityhl"][s], pred["lifohl"][s])


if __name__ == "__main__":
    main()
