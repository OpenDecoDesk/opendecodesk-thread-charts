"""The window, driven on the invented charts with its dialogs stubbed. Skipped where Tk or a display isn't
available."""

import gc
import os
import shutil
import tempfile
import unittest
from unittest import mock

# ONE Tk window for all the tests, cleared between them: Tk 9.1 on macOS hangs or crashes when a program
# opens a new Tk window after closing one, and opening only one is better practice anyway.
try:
    import tkinter as tk
    _ROOT = tk.Tk()
    HAVE_TK = True
except Exception:  # no Tk in this Python, or no display
    _ROOT = None
    HAVE_TK = False

from thread_charts import charts
from tests import make_fixtures as mf


@unittest.skipUnless(HAVE_TK, "Tk or a display isn't available")
class AppTests(unittest.TestCase):
    def setUp(self):
        from thread_charts import app as app_mod
        self.app_mod = app_mod
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        for name in ("sample_v1.tdb", "sample_v3.tdb", "sample_40.tch", "bad_header.tdb", "expected_40.tdb"):
            shutil.copy(os.path.join(mf.FIXTURES, name), self.dir)
        self.settings_file = os.path.join(self.dir, "settings.json")
        self.root = _ROOT
        self.hide_window()
        self.patches = [mock.patch.object(app_mod.messagebox, n) for n in
                        ("showerror", "askyesno", "askyesnocancel")]
        self.showerror, self.askyesno, self.askyesnocancel = (p.start() for p in self.patches)
        self.app = app_mod.App(self.root, settings_file=self.settings_file)
        self.root.update()

    def tearDown(self):
        self.app._stop()
        for p in self.patches:
            p.stop()
        for widget in self.root.winfo_children():
            widget.destroy()
        self.root.protocol("WM_DELETE_WINDOW", "")
        self.root.update_idletasks()
        gc.collect()
        self.tmp.cleanup()

    def hide_window(self):
        """Keep the test window out of sight. Tk 9.1 on macOS crashes (inside Tk) when a withdrawn window is
        updated, so there the window is left up and moved off-screen instead."""
        if tk.TkVersion >= 9 and self.root.tk.call("tk", "windowingsystem") == "aqua":
            self.root.geometry("+-3000+-3000")
        else:
            self.root.withdraw()

    def path(self, name):
        return os.path.join(self.dir, name)

    def numbers(self, tree):
        return [tree.item(i, "text").strip() for i in tree.get_children()]

    def select(self, numbers):
        tree = self.app.source_tree
        tree.selection_set([i for i in tree.get_children() if tree.item(i, "text").strip() in numbers])
        self.root.update()

    def enabled(self, widget):
        return not widget.instate(["disabled"])

    # ---- source --------------------------------------------------------------------------
    def test_source_lists_the_chart_in_file_order(self):
        self.assertTrue(self.app.load_source(self.path("sample_v1.tdb")))
        self.assertEqual(self.numbers(self.app.source_tree), [n for n, rgb in mf.V1_THREADS])
        row = self.app.source_tree.item(self.app.source_tree.get_children()[0])
        self.assertEqual(row["values"][1], "12, 34, 56")
        self.assertTrue(row["image"], "each row shows a color swatch")

    def test_filter_on_number_or_name_each_keystroke(self):
        self.app.load_source(self.path("sample_40.tch"))
        self.app.filter_var.set("9003")
        self.assertEqual(self.numbers(self.app.source_tree), ["900301", "900302", "900303", "900304"])
        self.app.filter_var.set("90030")
        self.app.filter_var.set("900302")
        self.assertEqual(self.numbers(self.app.source_tree), ["900302"])
        self.app.filter_var.set("EMB")           # name, any case
        self.assertEqual(self.numbers(self.app.source_tree), ["900304"])
        self.app.filter_var.set("")
        self.assertEqual(len(self.numbers(self.app.source_tree)), 5)

    def test_bad_source_leaves_the_list_as_it_was(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.assertFalse(self.app.load_source(self.path("bad_header.tdb")))
        self.showerror.assert_called_once()
        self.assertIn("PTT1", self.app.status_var.get())
        self.assertEqual(len(self.numbers(self.app.source_tree)), 5)
        self.assertEqual(self.app.source_var.get(), self.path("sample_v1.tdb"))

    def test_last_source_is_reopened(self):
        self.app.load_source(self.path("sample_v3.tdb"))
        again = self.app_mod.App(self.root, settings_file=self.settings_file)
        self.assertEqual(len(again.source.threads), len(mf.V3_THREADS))

    # ---- sorting -------------------------------------------------------------------------
    def click_heading(self, tree, column):
        self.root.tk.call(tree.heading(column, "command"))
        self.root.update()

    def test_headings_sort_up_down_and_back(self):
        self.app.load_source(self.path("sample_40.tch"))
        tree = self.app.source_tree
        threads = self.app.source.threads
        in_file = [t.number for t in threads]
        self.click_heading(tree, "name")
        by_name = [t.number for t in sorted(threads, key=lambda t: t.name.casefold())]
        self.assertEqual(self.numbers(tree), by_name)
        self.assertEqual(tree.heading("name", "text"), "NAME ▲")
        self.click_heading(tree, "name")
        self.assertEqual(self.numbers(tree), by_name[::-1])
        self.assertEqual(tree.heading("name", "text"), "NAME ▼")
        self.click_heading(tree, "name")
        self.assertEqual(self.numbers(tree), in_file)
        self.assertEqual(tree.heading("name", "text"), "NAME")
        self.click_heading(tree, "rgb")
        self.click_heading(tree, "#0")
        self.assertEqual(self.numbers(tree), sorted(in_file))
        self.assertEqual(tree.heading("rgb", "text"), "COLOR (RGB)")
        self.app.filter_var.set("9003")
        self.assertEqual(self.numbers(tree), ["900301", "900302", "900303", "900304"])

    def test_sorting_the_destination_leaves_the_chart_alone(self):
        self.app.open_dest(self.path("sample_v1.tdb"))
        tree = self.app.dest_tree
        in_file = [t.number for t in self.app.dest.threads]
        tree.selection_set("1")
        self.click_heading(tree, "#0")
        self.click_heading(tree, "#0")
        self.assertEqual(self.numbers(tree), sorted(in_file, reverse=True))
        self.assertEqual([tree.item(i, "text").strip() for i in tree.selection()], [in_file[1]])
        self.assertEqual([t.number for t in self.app.dest.threads], in_file)
        self.assertFalse(self.app.has_unsaved_changes())
        self.app.remove_selected()   # the selected thread goes, not the one at its place in the list
        self.assertEqual([t.number for t in self.app.dest.threads], in_file[:1] + in_file[2:])

    def test_double_click_on_a_heading_does_not_copy(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.app.new_dest()
        self.select(["900101"])
        with mock.patch.object(self.app.source_tree, "identify_row", return_value=""):
            self.app._copy_clicked(mock.Mock(x=5, y=-5))
        self.assertEqual(self.app.dest.threads, [])
        with mock.patch.object(self.app.source_tree, "identify_row", return_value="0"):
            self.app._copy_clicked(mock.Mock(x=5, y=50))
        self.assertEqual(len(self.app.dest.threads), 1)

    # ---- the status message --------------------------------------------------------------
    def test_a_long_message_wraps_and_the_window_stays_the_same_size(self):
        self.app.status("Short.")
        self.root.update()
        size = (self.root.winfo_width(), self.root.winfo_height())
        widths = (self.app.source_tree.winfo_width(), self.app.dest_tree.winfo_width())
        needs = self.root.winfo_reqwidth()
        line = self.app.status_label.winfo_reqheight()
        self.app.status("A long message " * 30)
        self.root.update()
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()), size)
        self.assertEqual((self.app.source_tree.winfo_width(), self.app.dest_tree.winfo_width()), widths)
        self.assertEqual(self.root.winfo_reqwidth(), needs)
        self.assertGreater(self.app.status_label.winfo_reqheight(), line)

    # ---- copy ----------------------------------------------------------------------------
    def test_copy_is_disabled_until_there_is_a_destination(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.select(["900101"])
        self.assertFalse(self.enabled(self.app.copy_btn))
        self.app.new_dest()
        self.select(["900101"])
        self.assertTrue(self.enabled(self.app.copy_btn))

    def test_copy_twice_adds_once_and_says_so(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.app.new_dest()
        self.select(["900102"])
        self.app.copy_selected()
        self.app.copy_selected()
        self.assertEqual(self.numbers(self.app.dest_tree), ["900102"])
        self.assertIn("0 copied, 1 skipped (900102 already in the destination)", self.app.status_var.get())

    def test_copy_takes_only_visible_selected_rows(self):
        self.app.load_source(self.path("sample_40.tch"))
        self.app.new_dest()
        self.select(["900301", "900304"])
        self.app.filter_var.set("Ember")         # hides 900301; the selection keeps only what's shown
        self.app.copy_selected()
        self.assertEqual(self.numbers(self.app.dest_tree), ["900304"])

    def test_select_all_selects_visible_rows(self):
        self.app.load_source(self.path("sample_40.tch"))
        self.app.filter_var.set("9003")
        self.app._select_all(self.app.source_tree)
        self.assertEqual(len(self.app.source_tree.selection()), 4)

    def test_remove(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.app.new_dest()
        self.app._select_all(self.app.source_tree)
        self.app.copy_selected()
        tree = self.app.dest_tree
        tree.selection_set(tree.get_children()[1:3])
        self.root.update()
        self.assertTrue(self.enabled(self.app.remove_btn))
        self.app.remove_selected()
        self.assertEqual(self.numbers(tree), ["900101", "900110", "009001"])

    def test_brand_note_for_eld(self):
        self.app.load_source(self.path("sample_40.tch"))
        self.app.open_dest(self.path("sample_v1.tdb"))    # an ELD chart named "Sample Poly 60"
        self.select(["900304"])
        self.app.copy_selected()
        self.assertIn("From Sample Poly 40", self.app.status_var.get())

    # ---- format, name, save ---------------------------------------------------------------
    def test_format_buttons_follow_new_and_browse(self):
        self.app.new_dest()
        self.assertTrue(all(self.enabled(b) for b in self.app.format_btns))
        self.app.open_dest(self.path("sample_40.tch"))
        self.assertFalse(any(self.enabled(b) for b in self.app.format_btns))
        self.assertEqual(self.app.format_var.get(), charts.HATCH)
        self.assertEqual(self.app.name_var.get(), "sample_40")
        self.app.new_dest()
        self.assertTrue(all(self.enabled(b) for b in self.app.format_btns))

    def test_name_from_eld_chart(self):
        self.app.open_dest(self.path("sample_v3.tdb"))
        self.assertEqual(self.app.name_var.get(), mf.V3_NAME)

    def test_save_waits_for_a_good_name(self):
        self.app.new_dest()
        self.assertFalse(self.enabled(self.app.save_btn))
        self.app.name_var.set("a/b")
        self.assertFalse(self.enabled(self.app.save_btn))
        self.app.name_var.set("00 Sample Poly 40")
        self.assertTrue(self.enabled(self.app.save_btn))

    def test_new_eld_chart_matches_the_hand_built_one(self):
        self.app.load_source(self.path("sample_40.tch"))
        self.app.format_var.set(charts.ELD)
        self.app.new_dest()
        self.app.name_var.set(mf.NAME_40)
        out = os.path.join(self.dir, "out")
        os.mkdir(out)
        self.app._select_all(self.app.source_tree)
        self.app.copy_selected()
        with mock.patch.object(self.app_mod.filedialog, "askdirectory", return_value=out) as ask:
            self.assertTrue(self.app.save())
            self.app.copy_selected()
            self.app.save()
        self.assertEqual(ask.call_count, 1, "a new chart asks for its folder once")
        with open(os.path.join(out, mf.NAME_40 + ".tdb"), "rb") as fh, \
                open(self.path("expected_40.tdb"), "rb") as want:
            self.assertEqual(fh.read(), want.read())
        self.assertFalse(self.app.has_unsaved_changes())

    def test_new_hatch_chart(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.app.format_var.set(charts.HATCH)
        self.app._format_changed()
        self.app.new_dest()
        self.app.name_var.set("Mine")
        self.select(["900110", "009001"])
        self.app.copy_selected()
        self.assertTrue(self.app.save(folder=self.dir))
        back = charts.read_chart(self.path("Mine.tch"))
        self.assertEqual([(t.number, t.rgb) for t in back.threads], [("900110", (200, 16, 46)),
                                                                    ("009001", (101, 202, 33))])

    def test_adding_to_an_existing_chart_saves_in_place(self):
        # A chart saved by this app: the file is named after the chart name inside it.
        chart = self.path(mf.NAME_40 + ".tdb")
        shutil.copy(self.path("expected_40.tdb"), chart)
        self.app.load_source(self.path("sample_v3.tdb"))
        self.app.open_dest(chart)
        self.select(["900201", "900203", "900206"])
        self.app.copy_selected()
        self.assertTrue(self.app.save())
        self.askyesno.assert_not_called()       # replacing the opened file itself needs no question
        self.assertEqual(sorted(f for f in os.listdir(self.dir) if f.startswith("00 ")), [mf.NAME_40 + ".tdb"])
        back = charts.read_chart(chart)
        self.assertEqual(len(back.threads), len(mf.TCH_40) + 3)
        self.assertEqual([t.number for t in back.threads[-3:]], ["900201", "900203", "900206"])

    def test_renamed_chart_saves_beside_the_old_one(self):
        self.app.open_dest(self.path("sample_v1.tdb"))
        self.app.name_var.set("Renamed")
        self.assertTrue(self.app.has_unsaved_changes())
        self.assertTrue(self.app.save())
        self.assertTrue(os.path.exists(self.path("Renamed.tdb")))
        with open(self.path("sample_v1.tdb"), "rb") as fh, \
                open(os.path.join(mf.FIXTURES, "sample_v1.tdb"), "rb") as orig:
            self.assertEqual(fh.read(), orig.read())

    def test_overwriting_another_file_asks(self):
        self.app.open_dest(self.path("sample_v1.tdb"))
        self.app.name_var.set("sample_v3")
        self.askyesno.return_value = False
        self.assertFalse(self.app.save())
        self.askyesno.assert_called_once()
        self.assertEqual(charts.read_chart(self.path("sample_v3.tdb")).name, mf.V3_NAME, "left alone")

    # ---- unsaved changes ------------------------------------------------------------------
    def test_new_browse_and_close_ask_about_unsaved_changes(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.app.new_dest()
        self.select(["900101"])
        self.app.copy_selected()
        self.askyesnocancel.return_value = None          # Cancel: nothing changes
        self.app.new_dest()
        self.assertEqual(self.numbers(self.app.dest_tree), ["900101"])
        self.assertFalse(self.app.open_dest(self.path("sample_v3.tdb")))
        with mock.patch.object(self.root, "destroy") as destroy:
            self.app.close_window()
            destroy.assert_not_called()
            self.askyesnocancel.return_value = False     # Don't save: go ahead
            self.app.close_window()
            destroy.assert_called_once()
        self.assertEqual(self.askyesnocancel.call_count, 4)

    def test_no_question_when_nothing_changed(self):
        self.app.open_dest(self.path("sample_v1.tdb"))
        self.app.new_dest()
        self.askyesnocancel.assert_not_called()

    # ---- editing a destination thread ----------------------------------------------------
    def fake_dialog(self, result):
        """A stand-in for ThreadDialog that answers `result` (a function of the thread, or None)."""
        seen = {}

        class Fake:
            def __init__(self, parent, thread, others, kind):
                seen.update(thread=thread, others=others, kind=kind)
                self.thread = thread

            def show(self):
                return result(self.thread) if result else None
        return Fake, seen

    def dest_with_threads(self):
        self.app.load_source(self.path("sample_v1.tdb"))
        self.app.new_dest()
        self.app._select_all(self.app.source_tree)
        self.app.copy_selected()
        return self.app.dest_tree

    def test_edit_button_needs_exactly_one_thread(self):
        tree = self.dest_with_threads()
        self.assertFalse(self.enabled(self.app.edit_btn))
        tree.selection_set(tree.get_children()[1])
        self.root.update()
        self.assertTrue(self.enabled(self.app.edit_btn))
        tree.selection_set(tree.get_children()[1:3])
        self.root.update()
        self.assertFalse(self.enabled(self.app.edit_btn))

    def test_edit_replaces_the_thread_in_place(self):
        tree = self.dest_with_threads()
        tree.selection_set(tree.get_children()[1])
        Fake, seen = self.fake_dialog(lambda t: charts.Thread("900199", "Snowdrift", (250, 251, 252), "Mine"))
        self.app.edit_selected(dialog=Fake)
        self.assertEqual(seen["thread"].number, "900102")
        self.assertEqual(seen["kind"], charts.ELD)
        self.assertNotIn("900102", seen["others"], "a thread may keep its own number")
        self.assertEqual(self.numbers(tree), ["900101", "900199", "900107", "900110", "009001"])
        row = tree.item(tree.get_children()[1])
        self.assertEqual(row["values"][0], "Snowdrift")
        self.assertEqual(row["values"][1], "250, 251, 252")
        self.assertEqual(tree.selection(), (tree.get_children()[1],), "the edited row stays selected")
        self.assertIn("Thread 900102 (now 900199) changed", self.app.status_var.get())
        self.assertTrue(self.app.has_unsaved_changes())

    def test_cancel_or_no_change_leaves_it_alone(self):
        tree = self.dest_with_threads()
        self.app.name_var.set("Saved")
        self.assertTrue(self.app.save(folder=self.dir))
        tree.selection_set(tree.get_children()[0])
        for answer in (None, lambda t: t):
            Fake, seen = self.fake_dialog(answer)
            self.app.edit_selected(dialog=Fake)
            self.assertFalse(self.app.has_unsaved_changes())
        self.assertEqual(len(self.numbers(tree)), 5)

    def test_double_click_edits_that_row(self):
        tree = self.dest_with_threads()
        self.root.update()
        calls = []
        with mock.patch.object(self.app, "edit_selected", lambda: calls.append(tree.selection())):
            x, y, w, h = tree.bbox(tree.get_children()[2])
            self.app._edit_clicked(mock.Mock(y=y + h // 2))
        self.assertEqual(calls, [(tree.get_children()[2],)])

    def test_edited_thread_is_saved(self):
        tree = self.dest_with_threads()
        tree.selection_set(tree.get_children()[0])
        Fake, _ = self.fake_dialog(lambda t: charts.Thread(t.number, "Renamed", (9, 8, 7), t.brand))
        self.app.edit_selected(dialog=Fake)
        self.app.name_var.set("Edited")
        self.assertTrue(self.app.save(folder=self.dir))
        first = charts.read_chart(self.path("Edited.tdb")).threads[0]
        self.assertEqual((first.number, first.name, first.rgb), ("900101", "Renamed", (9, 8, 7)))

    # ---- the dialog itself ----------------------------------------------------------------
    def dialog(self, kind=charts.ELD, others=("900002",)):
        from thread_charts.thread_dialog import ThreadDialog
        d = ThreadDialog(self.root, charts.Thread("900001", "Dawn", (10, 20, 30), "Sample Poly 40"),
                         list(others), kind)
        self.root.update()
        return d

    def test_dialog_starts_with_the_thread(self):
        d = self.dialog()
        self.assertEqual((d.number_var.get(), d.name_var.get(), d.brand_var.get()),
                         ("900001", "Dawn", "Sample Poly 40"))
        self.assertEqual(d.rgb(), (10, 20, 30))
        self.assertEqual(d.hex_var.get(), "#0A141E")
        self.assertEqual(d.swatch.cget("background").upper(), "#0A141E")
        d.cancel()

    def test_dialog_rgb_and_hex_follow_each_other(self):
        d = self.dialog()
        d.rgb_vars[0].set("255")
        self.assertEqual(d.hex_var.get(), "#FF141E")
        d.hex_var.set("#00ff80")
        self.assertEqual(d.rgb(), (0, 255, 128))
        self.assertEqual(d.swatch.cget("background").upper(), "#00FF80")
        d.hex_var.set("#00f")              # half-typed: the values stay
        self.assertEqual(d.rgb(), (0, 255, 128))
        d.cancel()

    def test_dialog_color_picker(self):
        d = self.dialog()
        with mock.patch("thread_charts.thread_dialog.colorchooser.askcolor",
                        return_value=((200.0, 100.4, 0), "#c86400")) as ask:
            d.pick()
        self.assertEqual(ask.call_args.kwargs["color"], "#0A141E")
        self.assertEqual(d.rgb(), (200, 100, 0))
        self.assertEqual(d.hex_var.get(), "#C86400")
        with mock.patch("thread_charts.thread_dialog.colorchooser.askcolor", return_value=(None, None)):
            d.pick()                         # cancelled: nothing changes
        self.assertEqual(d.rgb(), (200, 100, 0))
        d.cancel()

    def test_dialog_ok_returns_every_field(self):
        d = self.dialog()
        d.number_var.set(" 900009 ")
        d.name_var.set("Dusk")
        d.brand_var.set("Other Brand")
        d.rgb_vars[2].set("99")
        self.assertTrue(d.ok())
        self.assertEqual(d.result, charts.Thread("900009", "Dusk", (10, 20, 99), "Other Brand"))

    def test_dialog_refuses_bad_values(self):
        d = self.dialog(kind=charts.HATCH)
        for setter, value, words in ((d.number_var, "900002", "already"), (d.number_var, "9x", "digits"),
                                     (d.name_var, "a,b", "comma")):
            d.number_var.set("900001")
            d.name_var.set("Dawn")
            setter.set(value)
            self.assertFalse(d.ok())
            self.assertIn(words, d.error_var.get())
        d.name_var.set("Dawn")
        d.rgb_vars[1].set("300")
        self.assertFalse(d.ok())
        self.assertIn("0 to 255", d.error_var.get())
        self.assertIsNone(d.result)
        d.cancel()

    # ---- updates ---------------------------------------------------------------------------
    def make(self, updater, version="2026.11.10.01"):
        self.app._stop()
        for widget in self.root.winfo_children():
            widget.destroy()
        self.app = self.app_mod.App(self.root, settings_file=self.settings_file, updater=updater, version=version)
        self.app._checker.join(5)
        self.settle()
        return self.app

    def settle(self, until=lambda: True):
        import time
        end = time.time() + 5
        while time.time() < end:
            self.root.update()
            if self.app._events.empty() and until():
                return
            time.sleep(0.02)

    def test_update_button_appears_and_installs(self):
        calls = []

        class Updater:
            def check(self, version):
                return {"version": "2026.12.05.01"} if version == "2026.11.10.01" else None

            def install(self, info, progress):
                progress("Downloading version 2026.12.05.01… 50%")
                calls.append("install")
                return "/new/app", True

            def launch(self, path):
                calls.append(("launch", path))

        app = self.make(Updater())
        self.assertEqual(app.update_btn.winfo_manager(), "grid")
        self.assertEqual(app.update_btn.cget("text"), "Click Here to Update to 2026.12.05.01")
        from thread_charts import look
        self.assertEqual(str(app.update_btn.cget("background")), look.ORANGE)
        with mock.patch.object(self.root, "destroy") as destroy:
            app.update_btn.invoke()
            self.settle(lambda: destroy.called)
        self.assertEqual(calls, ["install", ("launch", "/new/app")])
        self.assertTrue(destroy.called)

    def test_no_update_button_without_a_newer_release_or_internet(self):
        class Offline:
            def check(self, version):
                raise OSError("no internet")

        for updater in (self.app_mod.update, Offline()):
            app = self.make(updater, version="dev" if updater is self.app_mod.update else "2026.11.10.01")
            self.assertEqual(app.update_btn.winfo_manager(), "")

    def test_update_asks_about_unsaved_changes_and_a_failure_leaves_it_open(self):
        class Updater:
            installs = 0

            def check(self, version):
                return {"version": "2026.12.05.01"}

            def install(self, info, progress):
                Updater.installs += 1
                raise RuntimeError("The download didn't match")

        app = self.make(Updater())
        app.load_source(self.path("sample_v1.tdb"))
        app.new_dest()
        self.select([mf.V1_THREADS[0][0]])
        app.copy_selected()
        self.askyesnocancel.return_value = None  # Cancel
        app.update_btn.invoke()
        self.assertTrue(self.askyesnocancel.called)
        self.assertEqual(Updater.installs, 0, "cancelled: nothing downloaded")
        self.askyesnocancel.return_value = False  # don't save
        with mock.patch.object(self.root, "destroy") as destroy:
            app.update_btn.invoke()
            self.settle(lambda: self.showerror.called)
        self.assertEqual(Updater.installs, 1)
        self.assertIn("didn't match", self.showerror.call_args[0][1])
        self.assertIn("antivirus", self.showerror.call_args[0][1], "says what may be blocking it")
        self.assertIn("/releases/latest", self.showerror.call_args[0][1])
        self.assertFalse(destroy.called)
        self.assertFalse(app.update_btn.instate(["disabled"]), "can be tried again")

    def test_the_startup_check_can_be_turned_off(self):
        from thread_charts import settings
        asked = []

        class Updater:
            def check(self, version):
                asked.append(version)
                return {"version": "2026.12.05.01"}

        app = self.make(Updater())
        self.assertEqual(len(asked), 1, "on by default")
        self.assertTrue(app.check_updates_var.get())
        app.check_updates_chk.invoke()
        self.assertFalse(settings.load(self.settings_file)["checkUpdates"], "remembered")

        asked.clear()
        self.app._stop()
        for widget in self.root.winfo_children():
            widget.destroy()
        self.app = app = self.app_mod.App(self.root, settings_file=self.settings_file, updater=Updater(),
                                          version="2026.11.10.01")
        self.settle()
        self.assertEqual(asked, [], "not asked at startup")
        self.assertFalse(app.check_updates_var.get())
        self.assertEqual(app.update_btn.winfo_manager(), "")
        app.check_updates_chk.invoke()  # turned back on: asks now
        app._checker.join(5)
        self.settle(lambda: app.update_btn.winfo_manager() == "grid")
        self.assertEqual(len(asked), 1)
        self.assertEqual(app.update_btn.winfo_manager(), "grid")
        self.assertTrue(settings.load(self.settings_file)["checkUpdates"])

    def test_header_shows_the_version(self):
        from thread_charts import __version__
        self.assertEqual(self.app.version_label.cget("text"), __version__)
        self.assertIn(__version__, self.root.title())


@unittest.skipUnless(HAVE_TK, "Tk or a display isn't available")
class SelfTestTests(unittest.TestCase):
    def test_self_test_passes_from_source(self):
        from thread_charts import app as app_mod
        try:
            self.assertEqual(app_mod.self_test(_ROOT), [])
        finally:
            for widget in _ROOT.winfo_children():
                widget.destroy()
            _ROOT.protocol("WM_DELETE_WINDOW", "")


if __name__ == "__main__":
    unittest.main()
