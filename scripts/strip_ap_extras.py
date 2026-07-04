#!/usr/bin/env python3
"""Tighten the integer-AP observation level after add_integer_ap.py.

Removes, for the four queueing topologies (tandem, feedback, fork_join,
hybrid), the propositions that cannot hold or were judged confusing:

- busy-count equalities above the service capacity: ``*_count_eq_6/7/8``
- the busy-count overflow guard ``*_count_ge_9`` (busy <= c by construction)
- the departure divisibility screens ``dep_mod2/3/5``

The busy family then spans 0..c exactly (c = 5 in all four topologies).
Warehouse specs are left untouched: their per-station capacities are not
verified, so the wider family and its guard stay as a safety margin.

Run AFTER add_integer_ap.py. Processes configs/ and the %%simasm verify
cells in notebooks/. Idempotent.
"""

import argparse
import json
import re
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIGS_DIR = PROJECT_DIR / "configs"
NOTEBOOKS_DIR = PROJECT_DIR / "notebooks"

TOPOLOGIES = ("tandem", "feedback", "fork_join", "hybrid")

DROP_NAME = re.compile(r"(_count_eq_[678]$|_count_ge_9$|^dep_mod[235]$)")
LABEL_RE = re.compile(r'^\s*label\s+(\w+)\s+for\s+\w+:')
OBS_START_RE = re.compile(r'^\s*observable\s+(\w+)\s*:')
NAME_RE = re.compile(r'^\s*verification\s+(\w+)\s*:')


def should_drop(name):
    # "queue" guard: a queue stem ending in "_count" must never lose its
    # eq_6/7/8 labels; only busy-count and dep_mod propositions are dropped.
    return "queue" not in name and DROP_NAME.search(name) is not None


def strip_spec(text):
    """Return spec text with the dropped propositions removed, or None if
    nothing to do or the spec is out of scope."""
    lines = text.split("\n")

    spec_name = None
    for line in lines:
        m = NAME_RE.match(line)
        if m:
            spec_name = m.group(1)
            break
    if spec_name is None or not spec_name.startswith(TOPOLOGIES):
        return None

    out = []
    skipping_obs = False
    changed = False
    for line in lines:
        if skipping_obs:
            changed = True
            if line.strip() == "endobservable":
                skipping_obs = False
            continue
        m = OBS_START_RE.match(line)
        if m and should_drop(m.group(1)):
            skipping_obs = True
            changed = True
            continue
        m = LABEL_RE.match(line)
        if m and should_drop(m.group(1)):
            changed = True
            continue
        out.append(line)

    return "\n".join(out) if changed else None


def process_configs(only):
    changed, skipped = 0, 0
    for path in sorted(CONFIGS_DIR.rglob("*.simasm")):
        if only and only not in path.stem:
            continue
        new = strip_spec(path.read_text(encoding="utf-8"))
        if new is None:
            skipped += 1
            continue
        path.write_text(new, encoding="utf-8")
        changed += 1
    return changed, skipped


def process_notebooks(only):
    changed_cells, changed_files = 0, 0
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
            new = strip_spec(src)
            if new is None:
                continue
            cell["source"] = new.splitlines(keepends=True)
            changed_cells += 1
            file_changed = True
        if file_changed:
            path.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n",
                            encoding="utf-8")
            changed_files += 1
    return changed_cells, changed_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="name substring filter")
    args = ap.parse_args()
    c, s = process_configs(args.only)
    print(f"configs: {c} stripped, {s} skipped")
    cc, cf = process_notebooks(args.only)
    print(f"notebooks: {cc} cells stripped, {cf} files written")


if __name__ == "__main__":
    main()
