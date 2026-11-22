"""Check the golden times report on small report directories."""

import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "goldens_times", ROOT / "scripts" / "ci" / "goldens_times.py"
)
goldens_times = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(goldens_times)


def write_run(root, units, cases):
    """A report directory as `goldens --report-dir` writes it (ms per unit, us per case)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "times.tsv").write_text(
        "".join(f"{u}\t{ms}\n" for u, ms in units.items()), encoding="utf-8"
    )
    for unit, rows in cases.items():
        (root / "cases").mkdir(exist_ok=True)
        (root / "cases" / f"{unit}.tsv").write_text(
            "".join(f"{c}\t{us}\n" for c, us in rows.items()), encoding="utf-8"
        )


class GoldensTimesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="goldens times ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_reads_unit_and_case_times_and_skips_bad_lines(self):
        write_run(
            self.root / "now",
            {"a.b": 1500, "c": 20},
            {"a.b": {"case 1": 2_000_000, "case 2": 5}},
        )
        with (self.root / "now" / "times.tsv").open("a", encoding="utf-8") as f:
            f.write("no tab\nx\tnot a number\n")
        units, cases = goldens_times.read_run(self.root / "now")
        self.assertEqual(units, {"a.b": 1.5, "c": 0.02})
        self.assertEqual(cases, {"a.b": {"case 1": 2.0, "case 2": 5e-6}})

    def test_flags_only_a_large_slowdown(self):
        write_run(
            self.root / "base",
            {"slow": 20_000, "jitter": 1_000, "same": 60_000},
            {"slow": {"k": 1_000_000}},
        )
        write_run(
            self.root / "now",
            # 2x and +20 s: flagged. 3x but +2 s: jitter. 1.2x: not flagged.
            {"slow": 40_000, "jitter": 3_000, "same": 72_000, "added": 9_000},
            {"slow": {"k": 9_000_000}},
        )
        md, warnings = goldens_times.report(self.root / "now", self.root / "base")
        text = "\n".join(md)
        self.assertEqual(len(warnings), 1)
        self.assertIn("slow took 40.0 s, 2.00x its 20.0 s on main", warnings[0])
        self.assertIn("| `slow k` | 9.0 s | 1.0 s | 9.00x |", text)
        flagged = text.split("### Units at least")[1].split("###")[0]
        self.assertIn("`slow`", flagged)
        self.assertNotIn("`jitter`", flagged)
        self.assertNotIn("`same`", flagged)
        # The slowest-units table lists every unit, the new one without a base.
        self.assertIn("| `added` | 9.0 s | - | - |", text)

    def test_without_a_base_it_lists_the_slowest_and_never_warns(self):
        write_run(self.root / "now", {"u": 5_000}, {"u": {"k": 4_000_000}})
        md, warnings = goldens_times.report(self.root / "now", None)
        self.assertEqual(warnings, [])
        text = "\n".join(md)
        self.assertIn("No base run to compare with.", text)
        self.assertIn("| `u k` | 4.0 s |", text)

    def test_a_missing_report_is_a_note_not_an_error(self):
        md, warnings = goldens_times.report(self.root / "nothing", None)
        self.assertIn("kept no report", "\n".join(md))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(goldens_times.main(["--now", str(self.root / "nothing")]), 0)
        self.assertIn("kept no report", out.getvalue())


if __name__ == "__main__":
    unittest.main()
