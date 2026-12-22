"""The copy and save rules (thread_charts/rules.py) and the remembered settings."""

import json
import os
import tempfile
import unittest

from thread_charts import rules, settings
from thread_charts.charts import Thread


def t(number, brand="Sample Poly 40", name="", rgb=(1, 2, 3)):
    return Thread(number, name, rgb, brand)


class SortTests(unittest.TestCase):
    def order(self, threads, *how):
        return [i for i, _ in rules.sort_threads(list(enumerate(threads)), *how)]

    def test_numbers_sort_as_numbers(self):
        threads = [t("10"), t("9"), t("0100"), t("A2")]
        self.assertEqual(self.order(threads, "number"), [1, 0, 2, 3])
        self.assertEqual(self.order(threads, "number", True), [3, 2, 0, 1])
        self.assertEqual(self.order(threads, None), [0, 1, 2, 3])

    def test_names_ignore_case_and_equal_ones_keep_their_order(self):
        threads = [t("1", name="blue 10"), t("2", name="Blue 2"), t("3", name="amber"), t("4", name="Amber")]
        self.assertEqual(self.order(threads, "name"), [2, 3, 1, 0])

    def test_colors_sort_by_their_values(self):
        threads = [t("1", rgb=(100, 0, 0)), t("2", rgb=(20, 5, 0)), t("3", rgb=(20, 0, 9))]
        self.assertEqual(self.order(threads, "rgb"), [2, 1, 0])

    def test_a_long_list_of_numbers_is_cut_short(self):
        self.assertEqual(rules.list_numbers(["1", "2"]), "1, 2")
        text = rules.list_numbers([str(n) for n in range(100, 125)])
        self.assertTrue(text.endswith("118, 119 and 5 more"), text)


class CopyTests(unittest.TestCase):
    def test_appends_in_selection_order(self):
        dest = [t("900001")]
        out, added, skipped = rules.copy_threads(dest, [t("900003"), t("900002")])
        self.assertEqual([x.number for x in out], ["900001", "900003", "900002"])
        self.assertEqual(skipped, [])
        self.assertEqual(dest, [t("900001")], "the original list is left alone")

    def test_number_already_there_is_skipped(self):
        out, added, skipped = rules.copy_threads([t("900001")], [t("900001", name="Other"), t("900002")])
        self.assertEqual([x.number for x in out], ["900001", "900002"])
        self.assertEqual(out[0].name, "", "the destination's thread stays")
        self.assertEqual(skipped, ["900001"])

    def test_numbers_compared_trimmed(self):
        out, added, skipped = rules.copy_threads([t("900001")], [t(" 900001 ")])
        self.assertEqual(len(out), 1)
        self.assertEqual(skipped, ["900001"])

    def test_repeat_in_selection_first_wins(self):
        out, added, skipped = rules.copy_threads([], [t("900005", name="First"), t("900005", name="Second")])
        self.assertEqual([x.name for x in out], ["First"])
        self.assertEqual(skipped, ["900005"])

    def test_leading_zero_is_a_different_number(self):
        out, added, skipped = rules.copy_threads([t("9001")], [t("009001")])
        self.assertEqual(len(out), 2)

    def test_threads_are_copied_unchanged(self):
        src = Thread("900009", "Fern", (60, 120, 70), "Sample POLY 60")
        out, added, skipped = rules.copy_threads([], [src])
        self.assertEqual(out[0], src)


class NameTests(unittest.TestCase):
    def test_good_names(self):
        for name in ("00 Sample Poly 40", "Café colours", "a"):
            self.assertIsNone(rules.check_name(name), name)

    def test_bad_names(self):
        self.assertIn("name", rules.check_name(""))
        self.assertIn("name", rules.check_name("   "))
        self.assertIn("space", rules.check_name(" lead"))
        for c in '\\/:*?"<>|':
            self.assertIn(c, rules.check_name(f"a{c}b"))
        self.assertIn("Latin-1", rules.check_name("Snow ❄"))


class ThreadEditTests(unittest.TestCase):
    def check(self, number="900001", name="Dawn", brand="Sample Poly 40", rgb=(1, 2, 3), others=(), kind="eld"):
        return rules.check_thread(number, name, brand, rgb, list(others), kind)

    def test_good(self):
        self.assertIsNone(self.check())
        self.assertIsNone(self.check(number="009001", name="", brand=""))
        self.assertIsNone(self.check(rgb=(0, 255, 128), kind="hatch"))
        self.assertIsNone(self.check(name="Red, dark"), "ELD can hold a comma")

    def test_number(self):
        self.assertIn("number", self.check(number=" "))
        self.assertIn("digits", self.check(number="90A1"))
        self.assertIn("already", self.check(number="900002", others=[" 900002"]))

    def test_rgb(self):
        for rgb in ((256, 0, 0), (-1, 0, 0), (1, 2), (1.5, 2, 3)):
            self.assertIn("0 to 255", self.check(rgb=rgb), rgb)

    def test_text(self):
        self.assertIn("comma", self.check(name="Red, dark", kind="hatch"))
        self.assertIn("comma", self.check(brand="A,B", kind="hatch"))
        self.assertIn("line break", self.check(name="a\nb"))
        self.assertIn("Latin-1", self.check(name="Snow ❄"))
        self.assertIsNone(self.check(name="Snow ❄", kind="hatch"), "Hatch is saved as UTF-16")

    def test_hex(self):
        self.assertEqual(rules.parse_hex("#0a14FF"), (10, 20, 255))
        self.assertEqual(rules.parse_hex("0A14ff"), (10, 20, 255))
        for bad in ("", "#12345", "#GG0000", "#1234567"):
            self.assertIsNone(rules.parse_hex(bad), bad)
        self.assertEqual(rules.to_hex((10, 20, 255)), "#0A14FF")


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_path(self):
        self.assertEqual(rules.save_path(self.dir, "00 Chart", "eld"), os.path.join(self.dir, "00 Chart.tdb"))
        self.assertEqual(rules.save_path(self.dir, "Chart", "hatch"), os.path.join(self.dir, "Chart.tch"))

    def test_overwrite_question(self):
        opened = os.path.join(self.dir, "a.tdb")
        other = os.path.join(self.dir, "b.tdb")
        for p in (opened, other):
            with open(p, "wb") as fh:
                fh.write(b"x")
        self.assertFalse(rules.needs_overwrite_question(opened, opened), "the opened file itself")
        self.assertTrue(rules.needs_overwrite_question(other, opened), "a different file")
        self.assertTrue(rules.needs_overwrite_question(other, ""), "a new chart over an existing file")
        self.assertFalse(rules.needs_overwrite_question(os.path.join(self.dir, "new.tdb"), opened))

    def test_write_file_replaces_and_leaves_no_temp(self):
        p = os.path.join(self.dir, "c.tdb")
        rules.write_file(p, b"one")
        rules.write_file(p, b"two")
        with open(p, "rb") as fh:
            self.assertEqual(fh.read(), b"two")
        self.assertEqual(os.listdir(self.dir), ["c.tdb"])

    def test_failed_write_keeps_the_old_file(self):
        p = os.path.join(self.dir, "d.tdb")
        rules.write_file(p, b"old")
        with self.assertRaises(TypeError):
            rules.write_file(p, "not bytes")
        with open(p, "rb") as fh:
            self.assertEqual(fh.read(), b"old")
        self.assertEqual(os.listdir(self.dir), ["d.tdb"])


class BrandTests(unittest.TestCase):
    def test_other_brands_listed_once(self):
        added = [t("1", "Sample Poly 60"), t("2", "sample poly 40"), t("3", "Sample Poly 60"), t("4", "")]
        self.assertEqual(rules.brands_differ("00 Sample Poly 40", added), ["Sample Poly 60"])

    def test_no_destination_brand(self):
        self.assertEqual(rules.brands_differ("", [t("1", "Other")]), [])


class SettingsTests(unittest.TestCase):
    def test_round_trip_and_bad_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "settings.json")
            self.assertEqual(settings.load(path), settings.defaults())
            data = {"lastSource": "/x/a.tdb", "lastNewFolder": "/x", "newFormat": "hatch", "checkUpdates": False}
            self.assertTrue(settings.save(data, path))
            self.assertEqual(settings.load(path), data)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"lastSource": 3, "newFormat": "pdf", "checkUpdates": "no"}, fh)
            self.assertEqual(settings.load(path), settings.defaults())
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("not json")
            self.assertEqual(settings.load(path), settings.defaults())

    def test_path_is_per_app(self):
        self.assertIn("opendecodesk-thread-charts", settings.settings_path())


if __name__ == "__main__":
    unittest.main()
