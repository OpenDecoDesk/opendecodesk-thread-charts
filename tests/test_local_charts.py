"""Checks against real thread charts, which are never committed (they belong to the companies that make
the software and the thread). Put the charts in local-fixtures/ (git-ignored) with a checks.json listing
what to check; without it these tests are skipped.

local-fixtures/checks.json:
    {"checks": [
        {"kind": "roundtrip", "file": "a version-1 chart.tdb"},
        {"kind": "count", "file": "chart.tdb", "threads": 100},
        {"kind": "rgb", "file": "chart.tdb", "number": "1234", "rgb": [1, 2, 3]},
        {"kind": "converts_to", "file": "chart.tch", "name": "00 Chart name", "expected": "chart.tdb"}
    ]}

roundtrip: read and written back as version 1, the file is unchanged byte for byte.
converts_to: the .tch saved as ELD with that name is byte-identical to the expected .tdb (one proven in ELD).
"""

import json
import os
import unittest

from thread_charts import charts

LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "local-fixtures")
CHECKS = os.path.join(LOCAL, "checks.json")


def _load():
    try:
        with open(CHECKS, encoding="utf-8") as fh:
            return json.load(fh)["checks"]
    except FileNotFoundError:
        return None


def _bytes(name):
    with open(os.path.join(LOCAL, name), "rb") as fh:
        return fh.read()


@unittest.skipUnless(os.path.exists(CHECKS), "no local-fixtures/checks.json")
class LocalChartTests(unittest.TestCase):
    def test_checks(self):
        checks = _load()
        self.assertTrue(checks, "checks.json lists no checks")
        for i, c in enumerate(checks, 1):
            with self.subTest(check=i, kind=c["kind"], file=c["file"]):
                chart = charts.read_chart(os.path.join(LOCAL, c["file"]))
                if c["kind"] == "roundtrip":
                    self.assertEqual(charts.tdb_bytes(chart.name, chart.threads), _bytes(c["file"]))
                elif c["kind"] == "count":
                    self.assertEqual(len(chart.threads), c["threads"])
                elif c["kind"] == "rgb":
                    found = [t.rgb for t in chart.threads if t.number == c["number"]]
                    self.assertEqual(found, [tuple(c["rgb"])])
                elif c["kind"] == "converts_to":
                    out = charts.chart_bytes(charts.ELD, c["name"], chart.threads)
                    self.assertEqual(out, _bytes(c["expected"]))
                else:
                    self.fail(f"unknown check kind {c['kind']!r}")


if __name__ == "__main__":
    unittest.main()
