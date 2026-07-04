#!/usr/bin/env python3
"""Add integer-valued atomic propositions to MSRE verification specs.

Expands the boolean observation level to integer-valued families,
derived from the existing label expressions:

- each ``*queue*_nonempty`` label ("EXPR > 0") becomes an equality family
  ``*_eq_0 .. *_eq_KQ`` plus an overflow guard ``*_ge_{KQ+1}``
- each ``*_busy`` label becomes a busy-count family
  ``*_count_eq_0 .. *_count_eq_KS`` plus ``*_count_ge_{KS+1}``.
  Busy-count bases: "EXPR > 0" -> EXPR; "FREE < CAP" -> "CAP - FREE".
- for the queueing topologies (tandem, feedback, fork_join, hybrid),
  departure-counter modulo screens ``dep_mod2/3/5`` are added
  (EG/ACD: departure_count, DEVS: Sink_departure_count). The warehouse
  models use nonuniform counter names and are skipped.

Original boolean labels are kept. Processes both the config files under
configs/ and the %%simasm verify cells embedded in notebooks/. Idempotent:
specs already containing ``_eq_`` labels are left untouched.

Usage:
    python scripts/add_integer_ap.py                 # all configs + notebooks
    python scripts/add_integer_ap.py --only tandem_1 # filter by name substring
    python scripts/add_integer_ap.py --configs-only
    python scripts/add_integer_ap.py --notebooks-only
"""

import argparse
import json
import re
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIGS_DIR = PROJECT_DIR / "configs"
NOTEBOOKS_DIR = PROJECT_DIR / "notebooks"

KQ = 10  # queue-length equality family 0..KQ, guard >= KQ+1
KS = 8   # busy-count equality family 0..KS, guard >= KS+1
DEP_MODULI = (2, 3, 5)
DEP_EXPRS = {"EG": "departure_count", "ACD": "departure_count",
             "DEVS": "Sink_departure_count"}
DEP_TOPOLOGIES = ("tandem", "feedback", "fork_join", "hybrid")

LABEL_RE = re.compile(r'^(\s*)label\s+(\w+)\s+for\s+(\w+):\s*"([^"]+)"\s*$')
NAME_RE = re.compile(r'^\s*verification\s+(\w+)\s*:')


def busy_count_base(expr):
    """Derive a busy-count expression from a server_busy predicate."""
    if expr.endswith(" > 0"):
        return expr[: -len(" > 0")]
    if " < " in expr:
        free, cap = expr.split(" < ", 1)
        return f"{cap.strip()} - {free.strip()}"
    raise ValueError(f"unrecognized busy predicate shape: {expr!r}")


def queue_base(expr):
    if expr.endswith(" > 0"):
        return expr[: -len(" > 0")]
    raise ValueError(f"unrecognized queue predicate shape: {expr!r}")


def expand_spec(text):
    """Return the spec text with integer AP families added, or None if
    the spec is already expanded or has no labels block."""
    lines = text.split("\n")

    label_rows = []       # (name, model, expr) in file order
    labels_end = None     # index of the 'endlabels' line
    obs_end = None        # index of the 'endobservables' line
    spec_name = None

    for i, line in enumerate(lines):
        m = NAME_RE.match(line)
        if m:
            spec_name = m.group(1)
        m = LABEL_RE.match(line)
        if m:
            _, name, model, expr = m.groups()
            label_rows.append((name, model, expr))
        if line.strip() == "endlabels" and labels_end is None:
            labels_end = i
        if line.strip() == "endobservables" and obs_end is None:
            obs_end = i

    if labels_end is None or obs_end is None or not label_rows:
        return None
    if any("_eq_" in name for name, _, _ in label_rows):
        return None  # already expanded

    # group by label name, preserving model order
    grouped = {}
    for name, model, expr in label_rows:
        grouped.setdefault(name, []).append((model, expr))

    new_labels = []   # (name, [(model, expr), ...])

    for name, pairs in grouped.items():
        if name.endswith("_nonempty") and "queue" in name:
            bases = [(mdl, queue_base(e)) for mdl, e in pairs]
            stem = name[: -len("_nonempty")]
            for k in range(KQ + 1):
                new_labels.append((f"{stem}_eq_{k}",
                                   [(mdl, f"{b} == {k}") for mdl, b in bases]))
            new_labels.append((f"{stem}_ge_{KQ + 1}",
                               [(mdl, f"{b} >= {KQ + 1}") for mdl, b in bases]))
        elif name.endswith("_busy"):
            bases = [(mdl, busy_count_base(e)) for mdl, e in pairs]
            stem = name[: -len("_busy")]
            for k in range(KS + 1):
                new_labels.append((f"{stem}_count_eq_{k}",
                                   [(mdl, f"{b} == {k}") for mdl, b in bases]))
            new_labels.append((f"{stem}_count_ge_{KS + 1}",
                               [(mdl, f"{b} >= {KS + 1}") for mdl, b in bases]))

    models = list(dict.fromkeys(mdl for _, mdl, _ in label_rows))
    dep_ok = (spec_name is not None
              and spec_name.startswith(DEP_TOPOLOGIES)
              and all(mdl in DEP_EXPRS for mdl in models))
    if dep_ok:
        for mod in DEP_MODULI:
            new_labels.append((f"dep_mod{mod}",
                               [(mdl, f"{DEP_EXPRS[mdl]} % {mod} == 0")
                                for mdl in models]))

    if not new_labels:
        return None

    label_indent = " " * 8
    map_indent = " " * 12
    label_lines = []
    obs_lines = []
    for name, pairs in new_labels:
        for mdl, expr in pairs:
            label_lines.append(f'{label_indent}label {name} for {mdl}: "{expr}"')
        obs_lines.append(f"{label_indent}observable {name}:")
        for mdl, _ in pairs:
            obs_lines.append(f"{map_indent}{mdl} -> {name}")
        obs_lines.append(f"{label_indent}endobservable")

    out = (lines[:labels_end] + label_lines + lines[labels_end:obs_end]
           + obs_lines + lines[obs_end:])
    return "\n".join(out)


def process_configs(only):
    changed, skipped = 0, 0
    for path in sorted(CONFIGS_DIR.rglob("*.simasm")):
        if only and only not in path.stem:
            continue
        text = path.read_text(encoding="utf-8")
        new = expand_spec(text)
        if new is None:
            skipped += 1
            continue
        path.write_text(new, encoding="utf-8")
        changed += 1
    return changed, skipped


def process_notebooks(only):
    changed_cells, skipped_cells, changed_files = 0, 0, 0
    for path in sorted(NOTEBOOKS_DIR.glob("*.ipynb")):
        nb = json.loads(path.read_text(encoding="utf-8"))
        file_changed = False
        for cell in nb["cells"]:
            if cell.get("cell_type") != "code":
                continue
            src = "".join(cell["source"])
            if not src.lstrip().startswith("%%simasm verify"):
                continue
            if only and only not in src:
                continue
            new = expand_spec(src)
            if new is None:
                skipped_cells += 1
                continue
            cell["source"] = new.splitlines(keepends=True)
            changed_cells += 1
            file_changed = True
        if file_changed:
            path.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n",
                            encoding="utf-8")
            changed_files += 1
    return changed_cells, skipped_cells, changed_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="name substring filter")
    ap.add_argument("--configs-only", action="store_true")
    ap.add_argument("--notebooks-only", action="store_true")
    args = ap.parse_args()

    if not args.notebooks_only:
        c, s = process_configs(args.only)
        print(f"configs: {c} expanded, {s} skipped")
    if not args.configs_only:
        cc, sc, cf = process_notebooks(args.only)
        print(f"notebooks: {cc} cells expanded, {sc} cells skipped, "
              f"{cf} files written")


if __name__ == "__main__":
    main()
