"""Profile figure of Section V-B: macro-step refinement profiles against model size.

One figure, three rows by four topology columns:
  row 1  K (shared macro-step count, mean over 30 seeds) with the closed-form
         reference line A(1 + n), A(1 + 2n) or A(1 + 2(m + b)), A = 400;
  row 2  Avg (mean computation-segment length) per formalism, with the
         closed-form reference lines where they exist (tandem, feedback,
         fork-join);
  row 3  Time (mean wall-clock seconds of one replication, log scale) per
         formalism, bars from the fastest to the slowest of the 30 replications
         (c5_timing_dispersion.py reports the coefficient of variation).

Inputs : results/<pair>/*_msre_results.json                               (K, totals)
         results/runtime/<formalism>/<model>.json                          (replication times)
Outputs: --out <dir>/fig_profiles.pdf and .png

Colors follow the dataviz reference palette (series 1 to 3, validated for
colorblind separation); marker shapes differ per series so identity does not
rest on color alone.

Usage: python scripts/c5_plot_profiles.py [--out DIR] [--A 400]
"""
import argparse
import json
import statistics as st
from pathlib import Path

import matplotlib
import matplotlib.ticker
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
RUNTIME = ROOT / "results" / "runtime"

SIZES = [1, 2, 3, 4, 5, 7, 10, 15, 20]
HYBRID = [(2, 2), (2, 3), (2, 4), (3, 2), (3, 3), (3, 4), (4, 2), (4, 3), (4, 4)]
TOPOS = [("tandem", "Tandem"), ("feedback", "Feedback"), ("fork_join", "Fork-join"), ("hybrid", "Hybrid")]
FORMS = [("eg", "EG", "#2a78d6", "o"), ("acd", "ACD", "#eb6834", "s"), ("devs", "DEVS", "#1baf7a", "^")]
GRID = "#e6e5e1"
REF = "#9a9994"
INK = "#0b0b0b"
INK2 = "#52514e"


def cfg_names(topo):
    return [f"{topo}_{n}" for n in SIZES] if topo != "hybrid" else [f"hybrid_{m}_{b}" for m, b in HYBRID]


def msre_means(name):
    """K, and per-formalism total, as means over the 30 seeds."""
    d = {p: json.loads((RESULTS / p / f"{name}_{p}_msre_results.json").read_text())["per_seed_results"]
         for p in ("eg_acd", "eg_devs", "acd_devs")}
    K = st.mean(r["boundaries_checked"] for r in d["eg_acd"])
    tot = {"eg": st.mean(r["total_steps_a"] for r in d["eg_acd"]),
           "acd": st.mean(r["total_steps_b"] for r in d["eg_acd"]),
           "devs": st.mean(r["total_steps_b"] for r in d["eg_devs"])}
    return K, tot


def runtime(name, form):
    p = RUNTIME / form / f"{name}_{form}.json"
    if not p.exists():
        return None
    reps = json.loads(p.read_text())["replications"]
    if len(reps) < 30:  # collection in progress or incomplete
        return None
    w = [r["runtime_sec"] for r in reps]
    m = st.mean(w)
    s = st.stdev(w)
    return m, (m - min(w), max(w) - m), s / m


def ref_K(topo, x, A):
    if topo == "tandem" or topo == "fork_join":
        return [A * (1 + n) for n in x]
    if topo == "feedback":
        return [A * (1 + 2 * n) for n in x]
    return [A * (1 + 2 * (m + b)) for m, b in HYBRID]


def ref_avg(topo, form, x):
    f = {
        ("tandem", "eg"): lambda n: (1 + 2 * n) / (1 + n),
        ("tandem", "acd"): lambda n: 3.0,
        ("tandem", "devs"): lambda n: (1 + 2 * n) / (1 + n),
        ("feedback", "eg"): lambda n: (1 + 4 * n) / (1 + 2 * n),
        ("feedback", "acd"): lambda n: 3.0,
        ("feedback", "devs"): lambda n: (3 + 4 * n) / (1 + 2 * n),
        ("fork_join", "eg"): lambda n: (2 + 3 * n) / (1 + n),
        ("fork_join", "acd"): lambda n: 3 + 6 / (n + 1),
        ("fork_join", "devs"): lambda n: 3.0,
    }.get((topo, form))
    return [f(n) for n in x] if f else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--A", type=float, default=400.0)
    a = ap.parse_args()

    plt.rcParams.update({
        "font.family": "serif", "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8.5,
        "xtick.labelsize": 8, "ytick.labelsize": 8, "legend.fontsize": 8,
        "axes.edgecolor": GRID, "axes.linewidth": 0.6, "xtick.color": INK2, "ytick.color": INK2,
        "axes.labelcolor": INK, "text.color": INK, "pdf.fonttype": 42,
    })
    fig, axes = plt.subplots(3, 4, figsize=(7.16, 5.2))

    for col, (topo, title) in enumerate(TOPOS):
        names = cfg_names(topo)
        xs = SIZES if topo != "hybrid" else list(range(len(HYBRID)))
        xt = xs if topo != "hybrid" else [f"({m},{b})" for m, b in HYBRID]
        Ks, tots = [], {f: [] for f, *_ in FORMS}
        for n in names:
            K, tot = msre_means(n)
            Ks.append(K)
            for f in tots:
                tots[f].append(tot[f])

        # Row 1: K
        ax = axes[0, col]
        ax.plot(xs, ref_K(topo, SIZES if topo != "hybrid" else None, a.A), color=REF, lw=0.8, ls="--", zorder=1)
        ax.plot(xs, Ks, color=INK2, lw=2, marker="o", ms=4, mec="white", mew=0.8, zorder=3)
        ax.set_title(title, pad=3)
        if col == 0:
            ax.set_ylabel("K (macro-steps)")
        ax.set_ylim(0, None)
        ref_label = {"tandem": "400(1+n)", "feedback": "400(1+2n)", "fork_join": "400(1+n)", "hybrid": "400(1+2(m+b))"}[topo]
        ax.text(0.97, 0.06, ref_label, transform=ax.transAxes, ha="right", va="bottom", fontsize=8, color=REF)

        # Row 2: Avg
        ax = axes[1, col]
        for f, lab, colr, mk in FORMS:
            avg = [t / K for t, K in zip(tots[f], Ks)]
            r = ref_avg(topo, f, SIZES) if topo != "hybrid" else None
            if r:
                ax.plot(xs, r, color=REF, lw=0.8, ls="--", zorder=1)
            # DEVS markers hollow so the EG line stays visible where the two coincide (tandem)
            mfc = "white" if f == "devs" else colr
            mec = colr if f == "devs" else "white"
            ax.plot(xs, avg, color=colr, lw=2, marker=mk, ms=4.5 if f == "devs" else 4, mfc=mfc, mec=mec, mew=0.9,
                    label=lab, zorder=4 if f == "devs" else 3)
        if col == 0:
            ax.set_ylabel("Avg (applications\nper macro-step)")
        ax.set_ylim(1, 6.5)

        # Row 3: Time
        ax = axes[2, col]
        cvs = []
        for f, lab, colr, mk in FORMS:
            ms_, sd, xx = [], [], []
            for x, n in zip(xs, names):
                rt = runtime(n, f)
                if rt is None:
                    continue
                m, s, cv = rt
                ms_.append(m)
                sd.append(s)
                xx.append(x)
                cvs.append(cv)
            mfc = "white" if f == "devs" else colr
            mec = colr if f == "devs" else "white"
            # bars: fastest to slowest replication (range), markers smaller than in rows 1 and 2 so the bars show
            ax.errorbar(xx, ms_, yerr=[[lo for lo, hi in sd], [hi for lo, hi in sd]], color=colr, lw=1.4, marker=mk,
                        ms=2.6 if f == "devs" else 2.2, mfc=mfc, mec=mec, mew=0.6, elinewidth=1.0, capsize=2.2, capthick=1.0, label=lab,
                        zorder=4 if f == "devs" else 3)
        ax.set_yscale("log")
        ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200]))
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
        ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        if col == 0:
            ax.set_ylabel("Time (s, log scale)")
        ax.set_xlabel("n" if topo != "hybrid" else "(m, b)")

        for row in range(3):
            ax = axes[row, col]
            ax.grid(True, color=GRID, lw=0.6)
            ax.set_axisbelow(True)
            for sp in ("top", "right"):
                ax.spines[sp].set_visible(False)
            if topo == "hybrid":
                ax.set_xticks(xs)
                ax.set_xticklabels(xt if row == 2 else [""] * len(xs), rotation=60, fontsize=7)
            else:
                ax.set_xticks([1, 5, 10, 15, 20])
                if row < 2:
                    ax.set_xticklabels([])

    handles, labels = axes[1, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.96), h_pad=0.6, w_pad=0.8)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / "fig_profiles.pdf")
    fig.savefig(out / "fig_profiles.png", dpi=200)
    print("wrote", out / "fig_profiles.pdf")


if __name__ == "__main__":
    main()
