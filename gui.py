#!/usr/bin/env python3
"""vettoriale — GUI (tkinter) per la conversione PDF -> DXF/DWG."""
from __future__ import annotations

import os
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from vettoriale import Options, convert, find_oda_converter

try:  # drag&drop opzionale (pip install tkinterdnd2)
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _HAS_DND = True
except Exception:
    _HAS_DND = False


class App:
    def __init__(self, root: tk.Misc):
        self.root = root
        root.title("vettoriale — Convertitore PDF → DXF/DWG vettoriale")
        root.geometry("720x560")
        root.minsize(640, 500)

        pad = {"padx": 10, "pady": 6}
        main = ttk.Frame(root, padding=12)
        main.pack(fill="both", expand=True)

        # ---------------- file
        ffile = ttk.LabelFrame(main, text="File", padding=10)
        ffile.pack(fill="x", **pad)
        ttk.Label(ffile, text="PDF sorgente:").grid(row=0, column=0, sticky="w")
        self.var_pdf = tk.StringVar()
        self.ent_pdf = ttk.Entry(ffile, textvariable=self.var_pdf)
        self.ent_pdf.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(ffile, text="Sfoglia…", command=self.pick_pdf).grid(row=0, column=2)
        ttk.Label(ffile, text="Output (.dxf o .dwg):").grid(row=1, column=0, sticky="w")
        self.var_out = tk.StringVar()
        ttk.Entry(ffile, textvariable=self.var_out).grid(row=1, column=1, sticky="ew", padx=6)
        ttk.Button(ffile, text="Sfoglia…", command=self.pick_out).grid(row=1, column=2)
        ffile.columnconfigure(1, weight=1)

        # ---------------- opzioni
        fopt = ttk.LabelFrame(main, text="Opzioni di conversione", padding=10)
        fopt.pack(fill="x", **pad)
        ttk.Label(fopt, text="Pagine:").grid(row=0, column=0, sticky="w")
        self.var_pages = tk.StringVar(value="all")
        ttk.Entry(fopt, textvariable=self.var_pages, width=14).grid(row=0, column=1, sticky="w", padx=(2, 12))
        ttk.Label(fopt, text="Unità:").grid(row=0, column=2, sticky="w")
        self.var_units = tk.StringVar(value="auto")
        cb = ttk.Combobox(fopt, textvariable=self.var_units, state="readonly",
                          values=["auto", "mm", "cm", "m", "in", "ft", "pt", "unitless"],
                          width=9)
        cb.grid(row=0, column=3, sticky="w", padx=(2, 12))
        self.var_text = tk.BooleanVar(value=True)
        self.var_images = tk.BooleanVar(value=True)
        self.var_fills = tk.StringVar(value="solid")
        self.var_separate = tk.BooleanVar(value=False)
        ttk.Checkbutton(fopt, text="Testo editabile", variable=self.var_text).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(fopt, text="Immagini", variable=self.var_images).grid(
            row=1, column=2, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(fopt, text="Riempimenti:").grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Radiobutton(fopt, text="solidi (HATCH)", variable=self.var_fills, value="solid").grid(
            row=2, column=1, sticky="w", pady=(6, 0))
        ttk.Radiobutton(fopt, text="nessuno", variable=self.var_fills, value="none").grid(
            row=2, column=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(fopt, text="Un file DXF per pagina", variable=self.var_separate).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # ---------------- log
        flog = ttk.LabelFrame(main, text="Registro", padding=6)
        flog.pack(fill="both", expand=True, **pad)
        self.txt = tk.Text(flog, height=10, wrap="word", state="disabled",
                           font=("Consolas", 9))
        sb = ttk.Scrollbar(flog, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # ---------------- azioni
        fact = ttk.Frame(main)
        fact.pack(fill="x", **pad)
        self.btn = ttk.Button(fact, text="Converti", command=self.start)
        self.btn.pack(side="left")
        self.pb = ttk.Progressbar(fact, mode="indeterminate", length=180)
        self.pb.pack(side="left", padx=12)
        self.var_status = tk.StringVar(value="Pronto.")
        ttk.Label(fact, textvariable=self.var_status).pack(side="left", padx=8)

        if find_oda_converter():
            self.log("ODA File Converter rilevato: sarà prodotto il DWG binario quando richiesto.")
        else:
            self.log("Nota: per output .dwg binario installa ODA File Converter (gratuito):\n"
                     "https://www.opendesign.com/guestfile/oda-file-converter\n"
                     "Senza ODA l'output resta in DXF (compatibile con tutti i CAD).")

        if _HAS_DND:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", self.on_drop)

    # ------------------------------------------------------------ helpers
    def log(self, msg: str):
        self.txt.configure(state="normal")
        self.txt.insert("end", msg + "\n")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def pick_pdf(self):
        p = filedialog.askopenfilename(
            title="Scegli il PDF", filetypes=[("PDF", "*.pdf"), ("Tutti i file", "*.*")])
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
        self.log(f"\n=== Converto: {pdf} ===")
        t = threading.Thread(target=self._run, args=(pdf,), daemon=True)
        t.start()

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
            msg = (f"foglio {s.get('formato_foglio', '?')} · unità {s.get('unità', '?')} · "
                   f"pagine {', '.join(str(p) for p in s.get('pagine', []))}\n"
                   f"cerchi {s.get('cerchi', 0)} · archi {s.get('archi', 0)} · "
                   f"polilinee {s.get('polilinee', 0)} · riempimenti {s.get('riempimenti', 0)}\n"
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
            self.log("ERRORE:\n" + err)
            messagebox.showerror("Errore di conversione", err)
            return
        self.var_status.set("Completato.")
        self.log(msg)
        self.log(f"Output: {out}")
        messagebox.showinfo("Fatto", f"Conversione completata:\n{out}")


def main():
    root = TkinterDnD.Tk() if _HAS_DND else tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
