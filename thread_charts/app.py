"""The window: a source chart on the left, the chart being built on the right, Copy between them."""

import logging
import os
import queue
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__
from . import charts
from . import look
from . import rules
from . import settings as st
from . import update
from .thread_dialog import ThreadDialog

log = logging.getLogger("thread_charts")

APP_TITLE = "OpenDecoDesk Thread Charts"
CHART_TYPES = [("Thread charts", "*.tdb *.tch *.TDB *.TCH"), ("ELD chart", "*.tdb *.TDB"),
               ("Hatch chart", "*.tch *.TCH")]
HEADINGS = {"number": "NUMBER", "name": "NAME", "rgb": "COLOR (RGB)"}
FORMAT_LABELS = {charts.ELD: "ELD", charts.HATCH: "Hatch"}


class Destination:
    """The chart being built: opened from a file (`path` set) or new (no path until it's saved)."""

    def __init__(self, kind, name="", threads=(), path=""):
        self.kind = kind
        self.threads = list(threads)
        self.path = path
        self.saved_name = name if path else None   # the name it has on disk
        self.folder = os.path.dirname(path) if path else ""  # a new chart's folder, asked for once
        self.dirty = False

    @property
    def is_new(self):
        return not self.path


class App:
    def __init__(self, root, settings_file=None, updater=update, version=None, check_updates=True):
        self.root = root
        self.updater = updater
        self.version = version or __version__
        self.available = None       # the newer release, once one is found
        self.updating = False
        self._events = queue.Queue()
        self.settings_file = settings_file
        self.settings = st.load(settings_file)
        self.source = None          # charts.Chart
        self.dest = None            # Destination
        self._swatches = {}         # rgb -> PhotoImage (kept, or Tk drops the image)
        self._sorts = {}            # list -> (column, descending); a list not here is in chart order

        root.title(f"{APP_TITLE} {self.version}")
        root.minsize(1000, 560)
        look.apply(root)
        self._build()
        # Hold the window at its opening size, so that nothing shown later (a long message) resizes it.
        root.update_idletasks()
        root.geometry(f"{max(root.winfo_reqwidth(), 1000)}x{max(root.winfo_reqheight(), 560)}")
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        self._update_buttons()

        last = self.settings.get("lastSource") or ""
        if last and os.path.isfile(last):
            self.load_source(last, quiet=True)
        self._poll_id = root.after(100, self._poll)
        if check_updates and self.settings.get("checkUpdates", True):
            self.check_for_update()

    # ---- layout --------------------------------------------------------------------------
    def _build(self):
        self._build_header()
        outer = ttk.Frame(self.root, padding=(24, 16, 24, 14))
        outer.grid(row=2, column=0, sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)
        outer.columnconfigure(0, weight=1, uniform="side")
        outer.columnconfigure(2, weight=1, uniform="side")
        outer.rowconfigure(3, weight=1)

        # Left: the source chart.
        ttk.Label(outer, text="SOURCE", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        row = ttk.Frame(outer)
        row.grid(row=1, column=0, sticky="ew", pady=(6, 8))
        row.columnconfigure(0, weight=1)
        self.source_var = tk.StringVar()
        self.source_entry = ttk.Entry(row, textvariable=self.source_var)
        self.source_entry.grid(row=0, column=0, sticky="ew")
        self.source_entry.bind("<Return>", lambda e: self.load_source(self.source_var.get().strip()))
        self.source_btn = ttk.Button(row, text="Browse…", command=self.browse_source)
        self.source_btn.grid(row=0, column=1, padx=(6, 0))

        row = ttk.Frame(outer)
        row.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        row.columnconfigure(1, weight=1)
        ttk.Label(row, text="Filter:").grid(row=0, column=0, padx=(0, 6))
        self.filter_var = tk.StringVar()
        self.filter_entry = ttk.Entry(row, textvariable=self.filter_var)
        self.filter_entry.grid(row=0, column=1, sticky="ew")
        self.filter_var.trace_add("write", lambda *a: self._show_source())
        self.source_info = ttk.Label(row, text="", style="Muted.TLabel")
        self.source_info.grid(row=0, column=2, padx=(8, 0))

        self.source_tree = self._tree(outer, self._show_source)
        self.source_tree.master.grid(row=3, column=0, sticky="nsew")
        self.source_tree.bind("<Double-1>", self._copy_clicked)

        # Middle: Copy.
        mid = ttk.Frame(outer, padding=(16, 0))
        mid.grid(row=3, column=1, sticky="ns")
        mid.rowconfigure(0, weight=1)
        mid.rowconfigure(2, weight=1)
        self.copy_btn = ttk.Button(mid, text="Copy  ▶", command=self.copy_selected, style="Primary.TButton")
        self.copy_btn.grid(row=1, column=0)

        # Right: the chart being built.
        ttk.Label(outer, text="DESTINATION", style="Section.TLabel").grid(row=0, column=2, sticky="w")
        row = ttk.Frame(outer)
        row.grid(row=1, column=2, sticky="ew", pady=(6, 8))
        row.columnconfigure(0, weight=1)
        self.dest_var = tk.StringVar()
        self.dest_entry = ttk.Entry(row, textvariable=self.dest_var)
        self.dest_entry.grid(row=0, column=0, sticky="ew")
        self.dest_entry.bind("<Return>", lambda e: self.open_dest(self.dest_var.get().strip()))
        self.dest_btn = ttk.Button(row, text="Browse…", command=self.browse_dest)
        self.dest_btn.grid(row=0, column=1, padx=(6, 0))
        self.new_btn = ttk.Button(row, text="New", command=self.new_dest)
        self.new_btn.grid(row=0, column=2, padx=(4, 0))

        row = ttk.Frame(outer)
        row.grid(row=2, column=2, sticky="ew", pady=(0, 10))
        row.columnconfigure(5, weight=1)
        ttk.Label(row, text="Format:").grid(row=0, column=0, padx=(0, 4))
        self.format_var = tk.StringVar(value=self.settings.get("newFormat") or charts.ELD)
        self.format_btns = []
        for i, kind in enumerate((charts.ELD, charts.HATCH)):
            b = ttk.Radiobutton(row, text=FORMAT_LABELS[kind], value=kind, variable=self.format_var,
                                command=self._format_changed)
            b.grid(row=0, column=1 + i, padx=(0, 6))
            self.format_btns.append(b)
        ttk.Label(row, text="Name:").grid(row=0, column=4, padx=(10, 4))
        self.name_var = tk.StringVar()
        self.name_entry = ttk.Entry(row, textvariable=self.name_var)
        self.name_entry.grid(row=0, column=5, sticky="ew")
        self.name_var.trace_add("write", lambda *a: self._update_buttons())

        self.dest_tree = self._tree(outer, self._fill_dest)
        self.dest_tree.master.grid(row=3, column=2, sticky="nsew")
        self.dest_tree.bind("<Double-1>", self._edit_clicked)
        self.dest_tree.bind("<Return>", lambda e: self.edit_selected())

        # Bottom: what happened, then Remove and Save.
        self.status_var = tk.StringVar(value="Open a source chart, then Browse for a destination or start a New one.")
        # width=1: the label asks for next to no width, so a long message wraps in the space there is
        # instead of widening the list above it.
        self.status_label = ttk.Label(outer, textvariable=self.status_var, anchor="w", justify="left", width=1,
                                      style="Muted.TLabel")
        self.status_label.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self.status_label.bind("<Configure>", lambda e: self.status_label.configure(wraplength=e.width))
        bottom = ttk.Frame(outer)
        bottom.grid(row=4, column=2, sticky="e", pady=(12, 0))
        self.edit_btn = ttk.Button(bottom, text="Edit…", command=self.edit_selected)
        self.edit_btn.grid(row=0, column=0, padx=(0, 6))
        self.remove_btn = ttk.Button(bottom, text="Remove", command=self.remove_selected)
        self.remove_btn.grid(row=0, column=1, padx=(0, 6))
        self.save_btn = ttk.Button(bottom, text="Save", command=self.save, style="Primary.TButton")
        self.save_btn.grid(row=0, column=2)

        for tree in (self.source_tree, self.dest_tree):
            tree.bind("<<TreeviewSelect>>", lambda e: self._update_buttons())
            for seq in ("<Control-a>", "<Control-A>", "<Command-a>", "<Command-A>"):
                try:
                    tree.bind(seq, lambda e, t=tree: self._select_all(t))
                except tk.TclError:  # no Command key outside macOS
                    pass

    def _build_header(self):
        """The row at the top, the same in every OpenDecoDesk app: the mark, the app's name, its version."""
        self._mark_img = _mark_icon(self.root)
        head, self.version_label = look.header(self.root, "Thread Charts", self.version, self._mark_img)
        # At the right-hand end, and only once a newer release has been found.
        self.update_btn = look.AccentButton(head, command=self.install_update, font=self.root._look_fonts["update"])
        self.update_btn.grid(row=0, column=5, sticky="e")
        self.update_btn.grid_remove()
        # Whether the app asks GitHub for a newer release each time it opens; ticking it asks straight away.
        self.check_updates_var = tk.BooleanVar(value=bool(self.settings.get("checkUpdates", True)))
        self.check_updates_chk = ttk.Checkbutton(head, text="Check for updates at startup",
                                                 variable=self.check_updates_var, command=self._check_updates_changed)
        self.check_updates_chk.grid(row=0, column=6, sticky="e", padx=(16, 0))

    def _tree(self, parent, refill):
        """A thread list: the color swatch and number, the name, the RGB. A click on a heading sorts by it;
        `refill` shows the list again in its new order."""
        frame = ttk.Frame(parent)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=("name", "rgb"), show="tree headings", selectmode="extended")
        for column, text in HEADINGS.items():
            tree.heading(self._tree_column(column), text=text, anchor="w",
                         command=lambda c=column: self._sort_by(tree, c, refill))
        tree.column("#0", width=130, stretch=False)
        tree.column("name", width=170, anchor="w", stretch=True)
        tree.column("rgb", width=130, anchor="w", stretch=False)
        bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        return tree

    @staticmethod
    def _tree_column(column):
        return "#0" if column == "number" else column

    def _sort_by(self, tree, column, refill):
        """A heading was clicked: sort by it, then the other way round, then back to the chart's own order.
        Only what's shown is sorted, never the chart."""
        now = self._sorts.pop(tree, None)
        if now != (column, True):
            self._sorts[tree] = (column, now == (column, False))
        by, descending = self._sorts.get(tree, (None, False))
        for c, text in HEADINGS.items():
            arrow = (" ▼" if descending else " ▲") if c == by else ""
            tree.heading(self._tree_column(c), text=text + arrow)
        refill()

    def _swatch(self, rgb):
        """A small square of the thread's color with a grey edge (so white shows on white)."""
        img = self._swatches.get(rgb)
        if img is None:
            img = tk.PhotoImage(master=self.root, width=16, height=12)
            img.put("#8A8F98", to=(0, 0, 16, 12))
            img.put("#%02x%02x%02x" % rgb, to=(1, 1, 15, 11))
            self._swatches[rgb] = img
        return img

    def _fill(self, tree, threads, keep_selection=True):
        """Show `threads` (index, Thread) in `tree`, in the order its headings ask for; rows that stay
        keep their selection."""
        selected = set(tree.selection()) if keep_selection else set()
        tree.delete(*tree.get_children())
        for i, t in rules.sort_threads(threads, *self._sorts.get(tree, (None, False))):
            iid = str(i)
            tree.insert("", "end", iid=iid, text=f" {t.number}", image=self._swatch(t.rgb),
                        values=(t.name, "%d, %d, %d" % t.rgb))
        still = [i for i in selected if tree.exists(i)]
        if still:
            tree.selection_set(still)

    @staticmethod
    def _select_all(tree):
        tree.selection_set(tree.get_children())
        return "break"

    def status(self, msg):
        self.status_var.set(msg)

    def _error(self, title, message):
        self.status(message)
        messagebox.showerror(title, message, parent=self.root)

    def _save_settings(self):
        st.save(self.settings, self.settings_file)

    # ---- source --------------------------------------------------------------------------
    def browse_source(self):
        start = os.path.dirname(self.source_var.get()) or os.path.dirname(self.settings.get("lastSource") or "")
        path = filedialog.askopenfilename(parent=self.root, title="Open a source thread chart",
                                          initialdir=start if os.path.isdir(start) else os.path.expanduser("~"),
                                          filetypes=CHART_TYPES)
        if path:
            self.load_source(path)

    def load_source(self, path, quiet=False):
        """Show the chart at `path` on the left. A file that can't be read leaves the list as it was."""
        try:
            chart = charts.read_chart(path)
        except charts.ChartError as e:
            if quiet:
                self.status(str(e))
            else:
                self._error("Open source chart", str(e))
            if self.source:
                self.source_var.set(self.source.path)
            return False
        self.source = chart
        self.source_var.set(path)
        self.source_entry.xview_moveto(1)
        self.settings["lastSource"] = path
        self._save_settings()
        self.source_tree.selection_set(())
        self._show_source()
        self.source_info.configure(text=f"{FORMAT_LABELS[chart.kind]}, {len(chart.threads)} threads")
        self.status(f"Opened {os.path.basename(path)}: {len(chart.threads)} threads.")
        self._update_buttons()
        return True

    def visible_source(self):
        """(index, thread) for the source rows the filter lets through, in file order."""
        if not self.source:
            return []
        q = self.filter_var.get().strip().casefold()
        return [(i, t) for i, t in enumerate(self.source.threads)
                if not q or q in t.number.casefold() or q in t.name.casefold()]

    def _show_source(self):
        self._fill(self.source_tree, self.visible_source())
        self._update_buttons()

    # ---- destination ---------------------------------------------------------------------
    def new_dest(self):
        if not self.confirm_discard():
            return
        self.dest = Destination(self.format_var.get())
        self.dest_var.set("")
        self.name_var.set("")
        self._show_dest()
        self.status(f"New {FORMAT_LABELS[self.dest.kind]} chart: give it a name, copy threads in, then Save.")
        self.name_entry.focus_set()

    def browse_dest(self):
        if not self.confirm_discard():
            return
        start = os.path.dirname(self.dest_var.get()) or self.settings.get("lastNewFolder") or ""
        path = filedialog.askopenfilename(parent=self.root, title="Open the chart to add threads to",
                                          initialdir=start if os.path.isdir(start) else os.path.expanduser("~"),
                                          filetypes=CHART_TYPES)
        if path:
            self.open_dest(path, confirmed=True)

    def open_dest(self, path, confirmed=False):
        """Open the chart at `path` as the destination; its format comes from the file."""
        if not confirmed and not self.confirm_discard():
            return False
        try:
            chart = charts.read_chart(path)
        except charts.ChartError as e:
            self._error("Open destination chart", str(e))
            self.dest_var.set(self.dest.path if self.dest else "")
            return False
        self.dest = Destination(chart.kind, chart.name, chart.threads, path)
        self.dest_var.set(path)
        self.dest_entry.xview_moveto(1)
        self.format_var.set(chart.kind)
        self.name_var.set(chart.name)
        self._show_dest()
        self.status(f"Opened {os.path.basename(path)} as the destination: {len(chart.threads)} threads.")
        return True

    def _fill_dest(self, keep_selection=True):
        self._fill(self.dest_tree, list(enumerate(self.dest.threads)) if self.dest else [], keep_selection)

    def _show_dest(self):
        self._fill_dest(keep_selection=False)
        if self.dest and self.dest.threads:
            self.dest_tree.see(str(len(self.dest.threads) - 1))
        self._update_buttons()

    def _format_changed(self):
        if self.dest and self.dest.is_new:
            self.dest.kind = self.format_var.get()
        self.settings["newFormat"] = self.format_var.get()
        self._save_settings()
        self._update_buttons()

    def has_unsaved_changes(self):
        d = self.dest
        if d is None:
            return False
        if d.is_new:
            return bool(d.threads) or d.dirty
        return d.dirty or self.name_var.get() != d.saved_name

    def confirm_discard(self):
        """True when it's fine to drop the destination: nothing unsaved, or the person saved or chose
        not to."""
        if not self.has_unsaved_changes():
            return True
        answer = messagebox.askyesnocancel(
            APP_TITLE, "The destination chart has changes that aren't saved.\n\nSave them first?",
            parent=self.root)
        if answer is None:
            return False
        if answer:
            return self.save()
        return True

    def close_window(self):
        if self.updating:
            return  # the update closes the window itself
        if self.confirm_discard():
            self._stop()
            self.root.destroy()

    def _stop(self):
        if getattr(self, "_poll_id", None):
            try:
                self.root.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None

    # ---- updates ---------------------------------------------------------------------------
    def _poll(self):
        """Hands what the background work found to the window (Tk may only be touched from its own thread)."""
        try:
            while True:
                kind, value = self._events.get_nowait()
                if kind == "update":
                    self._offer_update(value)
                elif kind == "status":
                    self.status(value)
                elif kind == "installed":
                    self._installed(*value)
        except queue.Empty:
            pass
        self._poll_id = self.root.after(100, self._poll)

    def check_for_update(self):
        """Asks in the background whether there's a newer release; the window works meanwhile. A
        failure (no internet) only goes in the log."""
        events, updater, version = self._events, self.updater, self.version  # not the window: see below

        def target():
            try:
                found = updater.check(version)
            except Exception as e:  # noqa: BLE001 — never worth interrupting anyone
                log.info("update check failed: %s", e)
                return
            if found:
                events.put(("update", found))

        # The thread gets only the queue: Tk objects freed on another thread abort the program.
        self._checker = threading.Thread(target=target, daemon=True)
        self._checker.start()

    def _check_updates_changed(self):
        on = bool(self.check_updates_var.get())
        self.settings["checkUpdates"] = on
        self._save_settings()
        log.info("check for updates at startup: %s", "on" if on else "off")
        if on and not self.available:
            self.check_for_update()

    def _offer_update(self, info):
        self.available = info
        self.update_btn.configure(text=f"Click Here to Update to {info['version']}")
        self.update_btn.grid()

    def install_update(self):
        """The update button: (after saving or dropping unsaved changes) download the newer release, put
        it in place and start it, then close."""
        if self.updating or not self.available or not self.confirm_discard():
            return
        info, updater, events = self.available, self.updater, self._events
        self.updating = True
        self.update_btn.state(["disabled"])
        self.status(f"Downloading version {info['version']}…")

        def target():
            try:
                result, error = updater.install(info, lambda msg: events.put(("status", msg))), None
            except Exception as e:  # noqa: BLE001 — shown to the person
                result, error = None, e
            events.put(("installed", (result, error)))

        self._installer = threading.Thread(target=target, daemon=True)
        self._installer.start()

    def _installed(self, result, error):
        self._installer.join(5)
        if error is None:
            path, replaced = result
            if not replaced:
                messagebox.showinfo(APP_TITLE, "This copy couldn't be replaced where it is, so the new version "
                                               f"is here:\n{path}\n\nUse that one from now on.", parent=self.root)
            try:
                self.updater.launch(path)
            except RuntimeError as e:
                error = e
        if error is not None:
            self.updating = False
            self.update_btn.state(["!disabled"])
            self._error("Update", update.failure_message(error))
            return
        self._stop()
        self.root.destroy()

    # ---- copy, remove, save --------------------------------------------------------------
    def copy_selected(self):
        if not (self.source and self.dest):
            return
        picked = [self.source.threads[int(i)] for i in self.source_tree.selection()]
        if not picked:
            self.status("Select threads on the left to copy.")
            return
        self.dest.threads, added, skipped = rules.copy_threads(self.dest.threads, picked)
        if added:
            self.dest.dirty = True
        self._show_dest()
        msg = f"{len(added)} copied"
        if skipped:
            msg += f", {len(skipped)} skipped ({rules.list_numbers(skipped)} already in the destination)"
        msg += "."
        if self.dest.kind == charts.ELD:
            other = rules.brands_differ(self.name_var.get(), added)
            if other:
                msg += (f" From {', '.join(other)}: saved as ELD, they take this chart's name as their brand.")
        self.status(msg)

    def _copy_clicked(self, event):
        """Double-click on a source thread copies (not on the headings, which sort, or the empty space)."""
        if self.source_tree.identify_row(event.y):
            self.copy_selected()
            return None
        return self._heading_clicked(self.source_tree, event)

    @staticmethod
    def _heading_clicked(tree, event):
        """The second of two quick clicks on a heading sorts again, like any other click there. Tk 9.1
        ignores it by itself (Tk 8.6 doesn't), so it's passed on as an ordinary press."""
        if tree.identify_region(event.x, event.y) == "heading":
            tree.tk.call("ttk::treeview::Press", tree, event.x, event.y)
        return "break"

    def _edit_clicked(self, event):
        """Double-click on a destination thread edits it (not on the headings or the empty space)."""
        row = self.dest_tree.identify_row(event.y)
        if row:
            self.dest_tree.selection_set(row)
            self.edit_selected()
            return "break"
        return self._heading_clicked(self.dest_tree, event)

    def edit_selected(self, dialog=ThreadDialog):
        """Edit the one destination thread selected: its number, name, brand and color."""
        if not self.dest:
            return
        picked = self.dest_tree.selection()
        if len(picked) != 1:
            self.status("Select one thread on the right to edit.")
            return
        i = int(picked[0])
        old = self.dest.threads[i]
        others = [t.number for j, t in enumerate(self.dest.threads) if j != i]
        new = dialog(self.root, old, others, self.dest.kind).show()
        if new is None or new == old:
            return
        self.dest.threads[i] = new
        self.dest.dirty = True
        self._show_dest()
        self.dest_tree.selection_set(str(i))
        self.dest_tree.see(str(i))
        self._update_buttons()
        changed = f"Thread {old.number}" + (f" (now {new.number})" if new.number != old.number else "")
        self.status(f"{changed} changed.")

    def remove_selected(self):
        if not self.dest:
            return
        gone = {int(i) for i in self.dest_tree.selection()}
        if not gone:
            return
        self.dest.threads = [t for i, t in enumerate(self.dest.threads) if i not in gone]
        self.dest.dirty = True
        self._show_dest()
        self.status(f"{len(gone)} removed.")

    def save(self, folder=None):
        """Write the destination. A new chart asks for its folder once (`folder` skips the question).
        True if it was saved."""
        d = self.dest
        name = self.name_var.get()
        problem = rules.check_name(name) if d else "Nothing to save."
        if problem:
            self._error("Save", problem)
            return False
        if not d.is_new:
            folder = os.path.dirname(d.path)
        elif d.folder:
            folder = d.folder
        elif folder is None:
            start = self.settings.get("lastNewFolder") or ""
            folder = filedialog.askdirectory(parent=self.root, title="Choose the folder to save the chart in",
                                             initialdir=start if os.path.isdir(start) else os.path.expanduser("~"))
            if not folder:
                return False
        target = rules.save_path(folder, name, d.kind)
        if rules.needs_overwrite_question(target, d.path):
            if not messagebox.askyesno(APP_TITLE, f"{os.path.basename(target)} is already in that folder.\n\n"
                                                  f"Replace it?", parent=self.root):
                return False
        try:
            data = charts.chart_bytes(d.kind, name, d.threads)
            rules.write_file(target, data)
        except charts.ChartError as e:
            self._error("Save", str(e))
            return False
        except OSError as e:
            self._error("Save", f"Couldn't save {os.path.basename(target)}: {e.strerror or e}")
            return False
        if d.is_new:
            d.folder = folder
            self.settings["lastNewFolder"] = folder
            self._save_settings()
        d.path, d.saved_name, d.dirty = target, name, False
        self.dest_var.set(target)
        self.dest_entry.xview_moveto(1)
        self._update_buttons()
        self.status(f"Saved {len(d.threads)} threads to {os.path.basename(target)} "
                    f"({FORMAT_LABELS[d.kind]}).")
        return True

    def _update_buttons(self):
        d = self.dest
        new = d is not None and d.is_new
        for b in self.format_btns:
            b.state(["!disabled"] if (d is None or new) else ["disabled"])
        self.copy_btn.state(["!disabled"] if (self.source and d and self.source_tree.selection())
                            else ["disabled"])
        self.remove_btn.state(["!disabled"] if (d and self.dest_tree.selection()) else ["disabled"])
        self.edit_btn.state(["!disabled"] if (d and len(self.dest_tree.selection()) == 1) else ["disabled"])
        name_ok = d is not None and rules.check_name(self.name_var.get()) is None
        self.save_btn.state(["!disabled"] if name_ok else ["disabled"])
        for w in (self.name_entry,):
            w.state(["!disabled"] if d else ["disabled"])


# ---- icons ---------------------------------------------------------------------------------------

def _icon_file(root, name):
    """An image from icons/: inside the PyInstaller bundle when frozen, else at the top of the source tree.
    None if it can't be read."""
    base = getattr(sys, "_MEIPASS", None) or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    try:
        return tk.PhotoImage(master=root, file=os.path.join(base, "icons", name))
    except tk.TclError:
        return None


def _window_icon(root):
    """The program's icon, for the window's title bar and the taskbar / dock."""
    return _icon_file(root, "icon.png")


def _mark_icon(root):
    """The OpenDecoDesk mark for the header: 24 px, or 48 px on a high-density screen (Tk's scaling is
    pixels per point, 1.33 on an ordinary screen)."""
    hidpi = float(root.tk.call("tk", "scaling")) >= 2
    return _icon_file(root, "mark-48.png" if hidpi else "mark-24.png")


# ---- self-test -----------------------------------------------------------------------------------

def self_test(root):
    """Opens the real window and checks it works end to end on an invented chart: the icons were
    bundled, a copy skips repeats, and the chart saves and reads back in both formats. CI runs it on each
    built app (`--self-test`). Returns a list of problems (empty when all is well)."""
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        if _window_icon(root) is None or _mark_icon(root) is None:
            problems.append("the icons weren't found")
        threads = [charts.Thread("900001", "Dawn", (250, 200, 150), "Sample Poly 40"),
                   charts.Thread("900002", "Dusk", (40, 30, 90), "Sample Poly 40")]
        src = os.path.join(tmp, "source.tch")
        with open(src, "wb") as fh:
            fh.write(charts.tch_bytes(threads))
        app = App(root, settings_file=os.path.join(tmp, "settings.json"), check_updates=False)
        root.update()
        if not app.load_source(src):
            problems.append("the source chart didn't open")
        for kind in (charts.ELD, charts.HATCH):
            app.format_var.set(kind)
            app._format_changed()
            app.new_dest()
            app.name_var.set("Self test " + kind)
            app._select_all(app.source_tree)
            app.copy_selected()
            app._select_all(app.source_tree)
            app.copy_selected()  # again: both are skipped
            if [t.number for t in app.dest.threads] != ["900001", "900002"]:
                problems.append(f"copying twice gave {[t.number for t in app.dest.threads]}")
            if not app.save(folder=tmp):
                problems.append(f"saving as {kind} failed: {app.status_var.get()}")
                continue
            back = charts.read_chart(app.dest.path)
            if [(t.number, t.name, t.rgb) for t in back.threads] != [(t.number, t.name, t.rgb) for t in threads]:
                problems.append(f"the {kind} chart didn't read back the same")
        root.update()
        app._stop()
    return problems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    root = tk.Tk()
    icon = _window_icon(root)
    if icon is not None:
        root.iconphoto(True, icon)
    if "--self-test" in argv:
        try:
            problems = self_test(root)
        except Exception as e:  # noqa: BLE001 — any failure is a failed self-test
            problems = [f"{type(e).__name__}: {e}"]
        print("self-test: " + ("ok" if not problems else "FAILED — " + "; ".join(problems)))
        root.destroy()
        sys.exit(1 if problems else 0)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    update.remove_replaced_copy()
    App(root)
    root.mainloop()
