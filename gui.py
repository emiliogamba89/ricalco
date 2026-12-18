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

try:  # drag&drop opzionale (pip install tkinterdnd2)
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _HAS_DND = True
except Exception:
    _HAS_DND = False

# palette
BG = "#1e2124"
PANEL = "#26292c"
FG = "#e8eaed"
ACCENT = "#4fc3f7"
DIM = "#9aa0a6"
OK = "#81c995"


class App:
    def __init__(self, root: tk.Misc):
        self.root = root
        root.title(f"ricalco {__version__} — PDF → DXF/DWG vettoriale")
        root.geometry("760x600")
        root.minsize(660, 520)
        root.configure(bg=BG)

        style = ttk.Style(root)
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
        style.configure("TButton", background=PANEL, foreground=FG,
                        padding=6)
        style.map("TButton", background=[("active", "#33373b")])
        style.configure("Accent.TButton", background=ACCENT, foreground="#101214",
                        padding=8, font=("", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#73d0ff")])
        style.configure("TCheckbutton", background=BG, foreground=FG)
        style.configure("TRadiobutton", background=BG, foreground=FG)
        style.configure("TEntry", fieldbackground=PANEL, foreground=FG)
        style.configure("TCombobox", fieldbackground=PANEL, foreground=FG)

        main = ttk.Frame(root, padding=14)
        main.pack(fill="both", expand=True)

        # ---------------- header
        head = ttk.Frame(main)
        head.pack(fill="x", pady=(0, 10))
        tk.Label(head, text="ricalco", bg=BG, fg=ACCENT,
                 font=("Segoe UI", 22, "bold")).pack(side="left")
        tk.Label(head, text="  PDF → DXF/DWG vettoriale", bg=BG, fg=DIM,
                 font=("Segoe UI", 11)).pack(side="left", pady=(8, 0))

        # ---------------- file
        ffile = ttk.LabelFrame(main, text=" File ", padding=10)
        ffile.pack(fill="x", pady=6)
        ttk.Label(ffile, text="PDF sorgente:").grid(row=0, column=0, sticky="w")
        self.var_pdf = tk.StringVar()
        ttk.Entry(ffile, textvariable=self.var_pdf).grid(
            row=0, column=1, sticky="ew", padx=6)
        ttk.Button(ffile, text="Sfoglia…", command=self.pick_pdf).grid(row=0, column=2)
        ttk.Label(ffile, text="Output:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.var_out = tk.StringVar()
        ttk.Entry(ffile, textvariable=self.var_out).grid(
            row=1, column=1, sticky="ew", padx=6, pady=(6, 0))
        ttk.Button(ffile, text="Sfoglia…", command=self.pick_out).grid(
            row=1, column=2, pady=(6, 0))
        ffile.columnconfigure(1, weight=1)

        # ---------------- opzioni
        fopt = ttk.LabelFrame(main, text=" Opzioni ", padding=10)
        fopt.pack(fill="x", pady=6)
        ttk.Label(fopt, text="Pagine:").grid(row=0, column=0, sticky="w")
        self.var_pages = tk.StringVar(value="all")
        ttk.Entry(fopt, textvariable=self.var_pages, width=12).grid(
            row=0, column=1, sticky="w", padx=(2, 14))
        ttk.Label(fopt, text="Unità:").grid(row=0, column=2, sticky="w")
        self.var_units = tk.StringVar(value="auto")
        ttk.Combobox(fopt, textvariable=self.var_units, state="readonly", width=9,
                     values=["auto", "mm", "cm", "m", "in", "ft", "pt",
                             "unitless"]).grid(row=0, column=3, sticky="w")
        self.var_text = tk.BooleanVar(value=True)
        self.var_images = tk.BooleanVar(value=True)
        self.var_fills = tk.StringVar(value="solid")
        self.var_separate = tk.BooleanVar(value=False)
        ttk.Checkbutton(fopt, text="Testo editabile",
                        variable=self.var_text).grid(row=1, column=0, columnspan=2,
                                                     sticky="w", pady=(8, 0))
        ttk.Checkbutton(fopt, text="Immagini",
                        variable=self.var_images).grid(row=1, column=2, columnspan=2,
                                                       sticky="w", pady=(8, 0))
        ttk.Label(fopt, text="Riempimenti:").grid(row=2, column=0, sticky="w",
                                                  pady=(6, 0))
        ttk.Radiobutton(fopt, text="solidi (HATCH)", variable=self.var_fills,
                        value="solid").grid(row=2, column=1, sticky="w", pady=(6, 0))
        ttk.Radiobutton(fopt, text="nessuno", variable=self.var_fills,
                        value="none").grid(row=2, column=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(fopt, text="Un file DXF per pagina",
                        variable=self.var_separate).grid(row=3, column=0, columnspan=4,
                                                         sticky="w", pady=(6, 0))

        # ---------------- log
        flog = ttk.LabelFrame(main, text=" Registro ", padding=6)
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

        # ---------------- azioni
        fact = ttk.Frame(main)
        fact.pack(fill="x")
        self.btn = ttk.Button(fact, text="  Converti  ", style="Accent.TButton",
                              command=self.start)
        self.btn.pack(side="left")
        self.pb = ttk.Progressbar(fact, mode="indeterminate", length=180)
        self.pb.pack(side="left", padx=12)
        self.var_status = tk.StringVar(value="Pronto.")
        ttk.Label(fact, textvariable=self.var_status, style="Dim.TLabel").pack(
            side="left")

        if find_oda_converter():
            self._log("ODA File Converter rilevato: verrà prodotto il DWG binario.", "ok")
        else:
            self._log("Per il DWG binario installa ODA File Converter (gratuito): "
                      "opendesign.com/guestfile/oda-file-converter", "dim")

        if _HAS_DND:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", self.on_drop)

    # ------------------------------------------------------------ helpers
    def _log(self, msg: str, tag: str | None = None):
        self.txt.configure(state="normal")
        self.txt.insert("end", msg + "\n", tag or ())
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def pick_pdf(self):
        p = filedialog.askopenfilename(
            title="Scegli il PDF", filetypes=[("PDF", "*.pdf"), ("Tutti", "*.*")])
        if p:
            self.var_pdf.set(p)
            if not self.var_out.get():
                self.var_out.set(os.path.splitext(p)[0] + ".dxf")

    def pick_out(self):
        p = filedialog.asksaveasfilename(
            title="Salva come", defaultextension=".dxf",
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
            messagebox.showerror("Errore", "Seleziona un file PDF esistente.")
            return
        self.btn.configure(state="disabled")
        self.pb.start(12)
        self.var_status.set("Conversione in corso…")
        self._log(f"Converto: {pdf}", "dim")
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
            msg = (f"foglio {s.get('formato_foglio', '?')} · unità "
                   f"{s.get('unita', '?')} · pagine "
                   f"{', '.join(str(p) for p in s.get('pagine', []))}\n"
                   f"cerchi {s.get('cerchi', 0)} · archi {s.get('archi', 0)} · "
                   f"polilinee {s.get('polilinee', 0)} · riempimenti "
                   f"{s.get('riempimenti', 0)}\n"
                   f"testi {s.get('testi', 0)} · immagini {s.get('immagini', 0)}")
            self.root.after(0, lambda: self._done(out, msg, None))
        except Exception as e:
            err = "".join(traceback.format_exception(e)).strip()
            self.root.after(0, lambda: self._done("", "", err))

    def _done(self, out: str, msg: str, err: str | None):
        self.pb.stop()
        self.btn.configure(state="normal")
        if err:
            self.var_status.set("Errore.")
            self._log("ERRORE:\n" + err)
            messagebox.showerror("Errore di conversione", err)
            return
        self.var_status.set("Completato.")
        self._log(msg, "ok")
        self._log(f"Output: {out}", "ok")
        messagebox.showinfo("Fatto", f"Conversione completata:\n{out}")


def main():
    root = TkinterDnD.Tk() if _HAS_DND else tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()