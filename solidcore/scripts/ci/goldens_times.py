"""Golden run times: the slowest units and cases, and what got slower than a base run.

`goldens --jobs N --report-dir D` keeps each unit's wall time in `D/times.tsv`
(`<unit>\t<milliseconds>`) and each case's run time in `D/cases/<unit>.tsv`
(`<case>\t<microseconds>`). CI uploads that directory as the `solidcore-goldens-times`
artifact. This script reads one such directory (`--now`) and, with `--base`, the same
directory from an earlier run (CI: the latest run on main). It prints a Markdown report
for the job summary and a GitHub `::warning` for each unit that got much slower.

It never fails a run: times depend on the runner and on what else ran beside a unit, so
a slowdown is a hint to look, not a verdict. Exit status is 0 unless the arguments are
wrong.

    python3 -I scripts/ci/goldens_times.py --now reports/goldens [--base DIR]
"""

import argparse
from pathlib import Path
import sys

# A unit is flagged when it took at least this many times its base time...
UNIT_RATIO = 1.5
# ...and at least this many more seconds (small units jitter by more than 50 %).
UNIT_MIN_DELTA_S = 10.0
# The same for single cases.
CASE_RATIO = 2.0
CASE_MIN_DELTA_S = 2.0
# Rows per table.
TOP = 15


def read_tsv(path, scale):
    """`<name>\\t<integer>` lines as {name: seconds}; other lines are skipped."""
    out = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        name, sep, value = line.rpartition("\t")
        if not sep:
            continue
        try:
            out[name] = int(value) / scale
        except ValueError:
            continue
    return out


def read_run(directory):
    """One report directory as (unit seconds, {unit: case seconds})."""
    directory = Path(directory)
    units = read_tsv(directory / "times.tsv", 1e3)
    cases = {u: read_tsv(directory / "cases" / f"{u}.tsv", 1e6) for u in units}
    return units, {u: c for u, c in cases.items() if c}


def slower(now, base, ratio, min_delta):
    """Names in both maps that took `ratio` times their base and `min_delta` more seconds,
    largest added time first, as (name, now, base)."""
    rows = [
        (name, t, base[name])
        for name, t in now.items()
        if name in base and t >= ratio * base[name] and t - base[name] >= min_delta
    ]
    return sorted(rows, key=lambda r: (r[2] - r[1], r[0]))


def seconds(t):
    """`12.3 s`, `45 ms` or `678 us`."""
    if t >= 1:
        return f"{t:.1f} s"
    if t >= 1e-3:
        return f"{t * 1e3:.0f} ms"
    return f"{t * 1e6:.0f} us"


def change(t, b):
    return f"{t / b:.2f}x" if b > 0 else "new"


def report(now_dir, base_dir=None):
    """The Markdown report and the warning lines, as two lists of lines."""
    units, cases = read_run(now_dir)
    md, warnings = ["## Golden times", ""], []
    if not units:
        md.append(f"No `times.tsv` in `{now_dir}`: the goldens step kept no report.")
        return md, warnings
    base_units, base_cases = read_run(base_dir) if base_dir else ({}, {})
    md.append(
        f"{len(units)} units, {seconds(sum(units.values()))} in all"
        + (
            f" ({seconds(sum(base_units.values()))} in the base run)."
            if base_units
            else ". No base run to compare with."
        )
    )
    md.append("")

    flagged = slower(units, base_units, UNIT_RATIO, UNIT_MIN_DELTA_S)
    if base_units:
        md.append(
            f"### Units at least {UNIT_RATIO}x and {UNIT_MIN_DELTA_S:.0f} s slower than the base run"
        )
        md.append("")
        if flagged:
            md += ["| unit | now | base | change |", "|---|---|---|---|"]
            for name, t, b in flagged:
                md.append(f"| `{name}` | {seconds(t)} | {seconds(b)} | {change(t, b)} |")
                warnings.append(
                    f"::warning title=Golden unit slower::{name} took {seconds(t)}, "
                    f"{change(t, b)} its {seconds(b)} on main"
                )
        else:
            md.append("None.")
        md.append("")

        case_rows = []
        for unit, now_cases in cases.items():
            for name, t, b in slower(
                now_cases, base_cases.get(unit, {}), CASE_RATIO, CASE_MIN_DELTA_S
            ):
                case_rows.append((f"{unit} {name}", t, b))
        case_rows.sort(key=lambda r: (r[2] - r[1], r[0]))
        md.append(
            f"### Cases at least {CASE_RATIO}x and {CASE_MIN_DELTA_S:.0f} s slower than the base run"
        )
        md.append("")
        if case_rows:
            md += ["| case | now | base | change |", "|---|---|---|---|"]
            for name, t, b in case_rows[:TOP]:
                md.append(f"| `{name}` | {seconds(t)} | {seconds(b)} | {change(t, b)} |")
        else:
            md.append("None.")
        md.append("")

    md += ["### Slowest units", "", "| unit | now | base | change |", "|---|---|---|---|"]
    for name, t in sorted(units.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP]:
        b = base_units.get(name)
        md.append(
            f"| `{name}` | {seconds(t)} | {seconds(b) if b is not None else '-'} | "
            f"{change(t, b) if b is not None else '-'} |"
        )
    md.append("")

    all_cases = [
        (f"{unit} {name}", t) for unit, c in cases.items() for name, t in c.items()
    ]
    if all_cases:
        md += ["### Slowest cases", "", "| case | now |", "|---|---|"]
        for name, t in sorted(all_cases, key=lambda r: (-r[1], r[0]))[:TOP]:
            md.append(f"| `{name}` | {seconds(t)} |")
        md.append("")
    return md, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--now", required=True, help="this run's report directory")
    parser.add_argument("--base", help="an earlier run's report directory")
    args = parser.parse_args(argv)
    md, warnings = report(args.now, args.base)
    print("\n".join(md))
    for w in warnings:
        print(w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
