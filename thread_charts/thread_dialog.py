"""The Edit thread dialog: a destination thread's number, name, brand and color, with the system color
picker or red / green / blue / hex values."""

import tkinter as tk
from tkinter import colorchooser, ttk

from . import charts
from . import look
from . import rules

ERROR_RED = look.RED


class ThreadDialog:
    """Edits `thread`. `show()` waits for OK or Cancel and returns the changed Thread, or None.
    The tests drive it without show(): set the variables, then call ok()."""

    def __init__(self, parent, thread, other_numbers, kind):
        self.thread = thread
        self.other_numbers = list(other_numbers)
        self.kind = kind
        self.result = None
        self._syncing = False

        top = self.top = tk.Toplevel(parent)
        top.title(f"Edit thread {thread.number}")
        top.transient(parent)
        top.resizable(False, False)
        top.configure(background=look.BG)
        body = ttk.Frame(top, padding=18)
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)

        self.number_var = tk.StringVar(value=thread.number)
        self.name_var = tk.StringVar(value=thread.name)
        self.brand_var = tk.StringVar(value=thread.brand)
        rows = (("Number:", self.number_var), ("Name:", self.name_var), ("Brand:", self.brand_var))
        self.entries = {}
        for r, (label, var) in enumerate(rows):
            ttk.Label(body, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 8))
            e = ttk.Entry(body, textvariable=var, width=34)
            e.grid(row=r, column=1, columnspan=2, sticky="ew", pady=3)
            self.entries[label] = e
        if kind == charts.ELD:
            ttk.Label(body, text="Saved as ELD, every thread's brand becomes the chart's Name.",
                      style="Muted.TLabel").grid(row=3, column=1, columnspan=2, sticky="w")

        # Color: a large swatch, the picker, then R G B and hex.
        ttk.Label(body, text="Color:").grid(row=4, column=0, sticky="nw", pady=(10, 0), padx=(0, 8))
        color = ttk.Frame(body)
        color.grid(row=4, column=1, columnspan=2, sticky="w", pady=(10, 0))
        self.swatch = tk.Frame(color, width=72, height=48, highlightthickness=1,
                               highlightbackground=look.BORDER, highlightcolor=look.BORDER)
        self.swatch.grid(row=0, column=0, rowspan=2, padx=(0, 10))
        self.pick_btn = ttk.Button(color, text="Pick color…", command=self.pick)
        self.pick_btn.grid(row=0, column=1, columnspan=4, sticky="w")

        values = ttk.Frame(color)
        values.grid(row=1, column=1, sticky="w", pady=(6, 0))
        self.rgb_vars = []
        for i, label in enumerate(("R", "G", "B")):
            ttk.Label(values, text=label).grid(row=0, column=2 * i, padx=(0 if i == 0 else 8, 3))
            var = tk.StringVar(value=str(thread.rgb[i]))
            sb = ttk.Spinbox(values, from_=0, to=255, increment=1, width=4, textvariable=var)
            sb.grid(row=0, column=2 * i + 1)
            var.trace_add("write", lambda *a: self._rgb_changed())
            self.rgb_vars.append(var)
        ttk.Label(values, text="Hex").grid(row=0, column=6, padx=(10, 3))
        self.hex_var = tk.StringVar(value=rules.to_hex(thread.rgb))
        self.hex_entry = ttk.Entry(values, textvariable=self.hex_var, width=8)
        self.hex_entry.grid(row=0, column=7)
        self.hex_var.trace_add("write", lambda *a: self._hex_changed())

        self.error_var = tk.StringVar()
        ttk.Label(body, textvariable=self.error_var, foreground=ERROR_RED, wraplength=320).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))

        buttons = ttk.Frame(body)
        buttons.grid(row=6, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.cancel).grid(row=0, column=0, padx=(0, 6))
        self.ok_btn = ttk.Button(buttons, text="OK", command=self.ok, default="active", style="Primary.TButton")
        self.ok_btn.grid(row=0, column=1)

        top.bind("<Return>", lambda e: self.ok())
        top.bind("<KP_Enter>", lambda e: self.ok())
        top.bind("<Escape>", lambda e: self.cancel())
        top.protocol("WM_DELETE_WINDOW", self.cancel)
        self._show_swatch(thread.rgb)

    # ---- color ---------------------------------------------------------------------------
    def rgb(self):
        """The three values as typed: ints, or None for one that isn't a whole number."""
        out = []
        for var in self.rgb_vars:
            try:
                out.append(int(var.get().strip()))
            except ValueError:
                out.append(None)
        return tuple(out)

    def _valid(self, rgb):
        return len(rgb) == 3 and all(isinstance(c, int) and 0 <= c <= 255 for c in rgb)

    def _show_swatch(self, rgb):
        self.swatch.configure(background=rules.to_hex(rgb))

    def _rgb_changed(self):
        if self._syncing:
            return
        rgb = self.rgb()
        if self._valid(rgb):
            self._syncing = True
            self.hex_var.set(rules.to_hex(rgb))
            self._syncing = False
            self._show_swatch(rgb)

    def _hex_changed(self):
        if self._syncing:
            return
        rgb = rules.parse_hex(self.hex_var.get())
        if rgb:
            self.set_rgb(rgb, from_hex=True)

    def set_rgb(self, rgb, from_hex=False):
        self._syncing = True
        for var, c in zip(self.rgb_vars, rgb):
            var.set(str(c))
        if not from_hex:
            self.hex_var.set(rules.to_hex(rgb))
        self._syncing = False
        self._show_swatch(rgb)

    def pick(self):
        """The system color picker, starting from the current color."""
        rgb = self.rgb()
        start = rules.to_hex(rgb) if self._valid(rgb) else rules.to_hex(self.thread.rgb)
        chosen, _ = colorchooser.askcolor(color=start, parent=self.top, title="Thread color")
        if chosen:
            self.set_rgb(tuple(max(0, min(255, int(round(c)))) for c in chosen))

    # ---- OK / Cancel -----------------------------------------------------------------------
    def ok(self):
        number, name, brand = self.number_var.get().strip(), self.name_var.get(), self.brand_var.get()
        rgb = self.rgb()
        problem = rules.check_thread(number, name, brand, rgb, self.other_numbers, self.kind)
        if problem:
            self.error_var.set(problem)
            return False
        self.result = charts.Thread(number, name, rgb, brand)
        self.top.destroy()
        return True

    def cancel(self):
        self.result = None
        self.top.destroy()

    def show(self):
        self.entries["Name:"].focus_set()
        self.entries["Name:"].select_range(0, "end")
        self.top.wait_visibility()
        self.top.grab_set()
        self.top.wait_window()
        return self.result
