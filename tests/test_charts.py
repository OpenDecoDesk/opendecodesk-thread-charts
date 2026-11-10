"""The chart formats (thread_charts/charts.py), on the invented charts in tests/fixtures/."""

import os
import tempfile
import unittest

from thread_charts import charts
from thread_charts.charts import ChartError, Thread
from tests import make_fixtures as mf

FIX = mf.FIXTURES


def fixture(name):
    return os.path.join(FIX, name)


def raw(name):
    with open(fixture(name), "rb") as fh:
        return fh.read()


class FixturesTests(unittest.TestCase):
    def test_fixtures_are_up_to_date(self):
        for name, data in mf.build().items():
            self.assertEqual(raw(name), data, f"{name}: run python3 -m tests.make_fixtures")


class TdbTests(unittest.TestCase):
    def test_v1_round_trip_is_byte_exact(self):
        # The core test of the writer: a chart read and written back is the same file, byte for byte.
        chart = charts.read_chart(fixture("sample_v1.tdb"))
        self.assertEqual(chart.kind, charts.ELD)
        self.assertEqual(chart.name, mf.V1_NAME)
        self.assertEqual(charts.tdb_bytes(chart.name, chart.threads), raw("sample_v1.tdb"))

    def test_v1_reads_every_thread_in_order(self):
        chart = charts.read_chart(fixture("sample_v1.tdb"))
        self.assertEqual([(t.number, t.rgb) for t in chart.threads], mf.V1_THREADS)
        self.assertTrue(all(t.name == "N/A" and t.brand == mf.V1_NAME for t in chart.threads))

    def test_leading_zero_is_kept(self):
        chart = charts.read_chart(fixture("sample_v1.tdb"))
        self.assertIn("009001", [t.number for t in chart.threads])

    def test_v3_reads_the_records_and_skips_the_table(self):
        chart = charts.read_chart(fixture("sample_v3.tdb"))
        self.assertEqual(chart.name, mf.V3_NAME)
        self.assertEqual(len(chart.threads), len(mf.V3_THREADS))
        by_number = {t.number: t.rgb for t in chart.threads}
        self.assertEqual(by_number["900203"], (219, 226, 241))

    def test_v3_saved_as_v1(self):
        chart = charts.read_chart(fixture("sample_v3.tdb"))
        again = charts.parse_tdb(charts.tdb_bytes(chart.name, chart.threads))
        self.assertEqual(again, (chart.name, chart.threads))

    def test_missing_header_is_a_clear_error(self):
        with self.assertRaisesRegex(ChartError, "PTT1"):
            charts.read_chart(fixture("bad_header.tdb"))

    def test_truncated_file_is_a_clear_error(self):
        with self.assertRaisesRegex(ChartError, r"ends early, in thread \d+ of 5"):
            charts.read_chart(fixture("truncated.tdb"))

    def test_empty_file(self):
        with self.assertRaisesRegex(ChartError, "PTT1"):
            charts.parse_tdb(b"")

    def test_header_only(self):
        with self.assertRaisesRegex(ChartError, "ends early"):
            charts.parse_tdb(b"PTT1\x01\x01")

    def test_text_outside_latin1_is_refused(self):
        with self.assertRaisesRegex(ChartError, "Latin-1"):
            charts.tdb_bytes("Chart", [Thread("900001", "Snow ❄", (1, 2, 3))])
        with self.assertRaisesRegex(ChartError, "Latin-1"):
            charts.tdb_bytes("Chart ❄", [])

    def test_empty_chart(self):
        data = charts.tdb_bytes("Empty", [])
        self.assertEqual(charts.parse_tdb(data), ("Empty", []))


class TchTests(unittest.TestCase):
    def test_reads_ascii_lf_skipping_blank_and_heading_lines(self):
        chart = charts.read_chart(fixture("sample_40.tch"))
        self.assertEqual(chart.kind, charts.HATCH)
        self.assertEqual(chart.name, "sample_40")
        self.assertEqual([(t.number, t.brand, t.name, t.rgb) for t in chart.threads],
                         [(n, b, c, rgb) for n, b, c, k, rgb in mf.TCH_40])

    def test_reads_utf16_crlf(self):
        chart = charts.read_chart(fixture("sample_60.tch"))
        self.assertEqual([(t.number, t.name, t.rgb) for t in chart.threads],
                         [(n, c, rgb) for n, b, c, k, rgb in mf.TCH_60])

    def test_saved_as_eld_matches_the_hand_built_chart(self):
        # The spec's "matches the proven charts" check, on invented data.
        for tch, name, expected in (("sample_40.tch", mf.NAME_40, "expected_40.tdb"),
                                    ("sample_60.tch", mf.NAME_60, "expected_60.tdb")):
            threads = charts.read_chart(fixture(tch)).threads
            self.assertEqual(charts.chart_bytes(charts.ELD, name, threads), raw(expected), tch)

    def test_tch_to_tdb_to_tch_keeps_every_thread(self):
        threads = charts.read_chart(fixture("sample_40.tch")).threads
        name, eld = charts.parse_tdb(charts.tdb_bytes(mf.NAME_40, threads))
        back = charts.parse_tch(charts.tch_bytes(eld))
        self.assertEqual([(t.number, t.name, t.rgb) for t in back], [(t.number, t.name, t.rgb) for t in threads])
        # The ELD brand ("00 Sample Poly 40") goes back to Hatch without the "00 ".
        self.assertTrue(all(t.brand == "Sample Poly 40" for t in back))

    def test_writes_utf16_bom_and_crlf(self):
        data = charts.tch_bytes([Thread("900001", "Dawn", (1, 2, 3), "00 Sample Poly 40")])
        self.assertTrue(data.startswith(b"\xff\xfe"))
        self.assertEqual(data.decode("utf-16"), "900001,Sample Poly 40,Dawn,A,1,2,3\r\n")

    def test_bad_lines(self):
        with self.assertRaisesRegex(ChartError, "Line 1 .* 6 fields"):
            charts.parse_tch(b"900001,Sample,Name,A,1,2\n")
        with self.assertRaisesRegex(ChartError, "outside 0"):
            charts.parse_tch(b"900001,Sample,Name,A,1,2,300\n")
        with self.assertRaisesRegex(ChartError, "three numbers"):
            charts.parse_tch(b"900001,Sample,Name,A,1,x,3\n")

    def test_a_comma_in_a_name_is_refused_on_save(self):
        with self.assertRaisesRegex(ChartError, "comma"):
            charts.tch_bytes([Thread("900001", "Red, dark", (1, 2, 3))])


class ReadChartTests(unittest.TestCase):
    def test_other_extensions_are_refused(self):
        with self.assertRaisesRegex(ChartError, r"isn't a thread chart"):
            charts.read_chart("design.dst")

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ChartError, "Can't open"):
                charts.read_chart(os.path.join(tmp, "gone.tdb"))

    def test_extension_case_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "UPPER.TDB")
            with open(path, "wb") as fh:
                fh.write(raw("sample_v1.tdb"))
            self.assertEqual(len(charts.read_chart(path).threads), 5)


if __name__ == "__main__":
    unittest.main()
