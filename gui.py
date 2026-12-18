#!/usr/bin/env python3
"""ricalco — GUI (tkinter) per la conversione PDF -> DXF/DWG."""
from __future__ import annotations

import os
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ricalco import __version__, Options, convert, find_oda_converter
from ricalco.i18n import t, set_lang, get_lang, SUPPORTED

try:  # drag&drop opzionale (pip install tkinterdnd2)
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _HAS_DND = True
except Exception:
    _HAS_DND = False

# palette (tema chiaro unico)
BG = "#f5f6f7"
PANEL = "#ffffff"
FG = "#202124"
ACCENT = "#1a73e8"
DIM = "#5f6368"
OK = "#188038"


class App:
    def __init__(self, root: tk.Misc):
        self.root = root
        root.title(f"ricalco {__version__}")
        root.geometry("760x600")
        root.minsize(660, 520)
        root.configure(bg=BG)

        # stato persistente tra i rebuild (cambio lingua)
        self.var_pdf = tk.StringVar()
        self.var_out = tk.StringVar()
        self.var_pages = tk.StringVar(value="all")
        self.var_units = tk.StringVar(value="auto")
        self.var_text = tk.BooleanVar(value=True)
        self.var_images = tk.BooleanVar(value=True)
        self.var_fills = tk.StringVar(value="solid")
        self.var_separate = tk.BooleanVar(value=False)
        self.var_lang = tk.StringVar(value=get_lang())
        self.var_status = tk.StringVar()
        self._log_lines: list[tuple[str, str | None]] = []

        self._setup_style()
        self.build()

    # ------------------------------------------------------------------ style
    def _setup_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(".", background=BG, foreground=FG,
                        fieldbackground=PANEL, borderwidth=0)
        style.configure("TFrame", background=BG)
        style.configure("TLabelframe", background=BG, foreground=ACCENT,
                        borderwidth=1)
        style.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Dim.TLabel", background=BG, foreground=DIM)
        style.configure("TButton", background="#e8eaed", foreground=FG, padding=6)
        style.map("TButton", background=[("active", "#d2d5d9")])
        style.configure("Accent.TButton", background=ACCENT, foreground="#ffffff",
                        padding=8, font=("", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#1765cc")])
        style.configure("TCheckbutton", background=BG, foreground=FG)
        style.configure("TRadiobutton", background=BG, foreground=FG)
        style.configure("TEntry", fieldbackground=PANEL, foreground=FG)
        style.configure("TCombobox", fieldbackground=PANEL, foreground=FG)

    # ------------------------------------------------------------------ build
    def build(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.root.configure(bg=BG)

        main = ttk.Frame(self.root, padding=14)
        main.pack(fill="both", expand=True)

        # ---------------- header
        head = ttk.Frame(main)
        head.pack(fill="x", pady=(0, 10))
        tk.Label(head, text="ricalco", bg=BG, fg=ACCENT,
                 font=("Segoe UI", 22, "bold")).pack(side="left")
        tk.Label(head, text="  " + t("gui_title"), bg=BG, fg=DIM,
                 font=("Segoe UI", 11)).pack(side="left", pady=(8, 0))
        # selettore lingua
        lang_box = ttk.Frame(head)
        lang_box.pack(side="right")
        tk.Label(lang_box, text="🌐", bg=BG, fg=DIM).pack(side="left")
        cb = ttk.Combobox(lang_box, textvariable=self.var_lang, state="readonly",
                          width=4, values=list(SUPPORTED))
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", self.on_lang)

        # ---------------- file
        ffile = ttk.LabelFrame(main, text=" " + t("gui_file") + " ", padding=10)
        ffile.pack(fill="x", pady=6)
        ttk.Label(ffile, text=t("gui_src")).grid(row=0, column=0, sticky="w")
        ttk.Entry(ffile, textvariable=self.var_pdf).grid(
            row=0, column=1, sticky="ew", padx=6)
        ttk.Button(ffile, text=t("gui_browse"),
                   command=self.pick_pdf).grid(row=0, column=2)
        ttk.Label(ffile, text=t("gui_out")).grid(row=1, column=0, sticky="w",
                                                 pady=(6, 0))
        ttk.Entry(ffile, textvariable=self.var_out).grid(
            row=1, column=1, sticky="ew", padx=6, pady=(6, 0))
        ttk.Button(ffile, text=t("gui_browse"),
                   command=self.pick_out).grid(row=1, column=2, pady=(6, 0))
        ffile.columnconfigure(1, weight=1)

        # ---------------- opzioni
        fopt = ttk.LabelFrame(main, text=" " + t("gui_opts") + " ", padding=10)
        fopt.pack(fill="x", pady=6)
        ttk.Label(fopt, text=t("gui_pages")).grid(row=0, column=0, sticky="w")
        ttk.Entry(fopt, textvariable=self.var_pages, width=12).grid(
            row=0, column=1, sticky="w", padx=(2, 14))
        ttk.Label(fopt, text=t("gui_units")).grid(row=0, column=2, sticky="w")
        ttk.Combobox(fopt, textvariable=self.var_units, state="readonly", width=9,
                     values=["auto", "mm", "cm", "m", "in", "ft", "pt",
                             "unitless"]).grid(row=0, column=3, sticky="w")
        ttk.Checkbutton(fopt, text=t("gui_text"),
                        variable=self.var_text).grid(row=1, column=0, columnspan=2,
                                                     sticky="w", pady=(8, 0))
        ttk.Checkbutton(fopt, text=t("gui_images"),
                        variable=self.var_images).grid(row=1, column=2, columnspan=2,
                                                       sticky="w", pady=(8, 0))
        ttk.Label(fopt, text=t("gui_fills")).grid(row=2, column=0, sticky="w",
                                                  pady=(6, 0))
        ttk.Radiobutton(fopt, text=t("gui_fills_solid"), variable=self.var_fills,
                        value="solid").grid(row=2, column=1, sticky="w", pady=(6, 0))
        ttk.Radiobutton(fopt, text=t("gui_fills_none"), variable=self.var_fills,
                        value="none").grid(row=2, column=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(fopt, text=t("gui_separate"),
                        variable=self.var_separate).grid(row=3, column=0, columnspan=4,
                                                         sticky="w", pady=(6, 0))

        # ---------------- log
        flog = ttk.LabelFrame(main, text=" " + t("gui_log") + " ", padding=6)
        flog.pack(fill="both", expand=True, pady=6)
        self.txt = tk.Text(flog, height=9, wrap="word", state="disabled",
                           bg=PANEL, fg=FG, insertbackground=FG,
                           font=("Consolas", 9), relief="flat")
        sb = ttk.Scrollbar(flog, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.txt.tag_configure("ok", foreground=OK)
        self.txt.tag_configure("dim", foreground=DIM)
        for msg, tag in self._log_lines:
            self._append(msg, tag)

        # ---------------- azioni
        fact = ttk.Frame(main)
        fact.pack(fill="x")
        self.btn = ttk.Button(fact, text="  " + t("gui_convert") + "  ",
                              style="Accent.TButton", command=self.start)
        self.btn.pack(side="left")
        self.pb = ttk.Progressbar(fact, mode="indeterminate", length=180)
        self.pb.pack(side="left", padx=12)
        ttk.Label(fact, textvariable=self.var_status, style="Dim.TLabel").pack(
            side="left")

        if _HAS_DND:
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self.on_drop)

    # ---------------------------------------------------------------- helpers
    def on_lang(self, _event=None):
        set_lang(self.var_lang.get())
        self.build()

    def _append(self, msg: str, tag: str | None):
        self.txt.configure(state="normal")
        self.txt.insert("end", msg + "\n", tag or ())
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def log(self, msg: str, tag: str | None = None):
        self._log_lines.append((msg, tag))
        self._append(msg, tag)

    def pick_pdf(self):
        p = filedialog.askopenfilename(
            title=t("gui_choose_pdf"), filetypes=[("PDF", "*.pdf"), ("Tutti", "*.*")])
        if p:
            self.var_pdf.set(p)
            if not self.var_out.get():
                self.var_out.set(os.path.splitext(p)[0] + ".dxf")

    def pick_out(self):
        p = filedialog.asksaveasfilename(
            title=t("gui_save_as"), defaultextension=".dxf",
            filetypes=[("DWG", "*.dwg"), ("DXF", "*.dxf")])
        if p:
            self.var_out.set(p)

    def on_drop(self, event):
        p = event.data.strip().strip("{}")
        if p.lower().endswith(".pdf") and os.path.exists(p):
            self.var_pdf.set(p)
            if not self.var_out.get():
                self.var_out.set(os.path.splitext(p)[0] + ".dxf")

    # --------------------------------------------------------- conversione
    def start(self):
        pdf = self.var_pdf.get().strip()
        if not pdf or not os.path.exists(pdf):
            messagebox.showerror(t("gui_err"), t("gui_err_sel"))
            return
        self.btn.configure(state="disabled")
        self.pb.start(12)
        self.var_status.set(t("gui_converting"))
        self.log(t("gui_converting_log") + f" {pdf}", "dim")
        threading.Thread(target=self._run, args=(pdf,), daemon=True).start()

    def _run(self, pdf: str):
        try:
            opts = Options(
                input_pdf=pdf,
                output=self.var_out.get().strip(),
                pages=self.var_pages.get().strip() or "all",
                units=self.var_units.get(),
                text=self.var_text.get(),
                images=self.var_images.get(),
                fills=self.var_fills.get(),
                separate_files=self.var_separate.get(),
                make_dwg=True,
            )
            out = convert(opts)
            s = opts.stats
            msg = (f"{t('sheet')} {s.get('formato_foglio', '?')} · "
                   f"{t('units')} {s.get('unita', '?')} · "
                   f"{t('pages')} {', '.join(str(p) for p in s.get('pagine', []))}\n"
                   f"{t('circles')} {s.get('cerchi', 0)} · {t('arcs')} "
                   f"{s.get('archi', 0)} · {t('polylines')} "
                   f"{s.get('polilinee', 0)} · {t('fills')} "
                   f"{s.get('riempimenti', 0)}\n"
                   f"{t('texts')} {s.get('testi', 0)} · {t('images')} "
                   f"{s.get('immagini', 0)}")
            self.root.after(0, lambda: self._done(out, msg, None))
        except Exception as e:
            err = "".join(traceback.format_exception(e)).strip()
            self.root.after(0, lambda: self._done("", "", err))

    def _done(self, out: str, msg: str, err: str | None):
        self.pb.stop()
        self.btn.configure(state="normal")
        if err:
            self.var_status.set(t("gui_err"))
            self.log("ERRORE:\n" + err)
            messagebox.showerror(t("gui_err_conv"), err)
            return
        self.var_status.set(t("gui_completed"))
        self.log(msg, "ok")
        self.log(f"Output: {out}", "ok")
        messagebox.showinfo(t("gui_done"), out)


def main():
    root = TkinterDnD.Tk() if _HAS_DND else tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()