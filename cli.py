#!/usr/bin/env python3
"""
vettoriale — Convertitore PDF -> DXF/DWG vettoriale ad alta fedelta'.

Uso:
    python cli.py disegno.pdf
    python cli.py disegno.pdf -o disegno.dwg
    python cli.py disegno.pdf --pages 1,3-5 --units mm --no-images
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vettoriale import Options, convert, find_oda_converter


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="vettoriale",
        description="Converte PDF vettoriali in DXF/DWG con entita' CAD "
                    "native (polilinee, archi, cerchi, testo editabile).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ap.add_argument("input", help="file PDF sorgente")
    ap.add_argument("-o", "--output", default="",
                    help="file di output (.dxf o .dwg)")
    ap.add_argument("--pages", default="all",
                    help="pagine da convertire: all, 1, 1,3,5-8")
    ap.add_argument("--units", default="auto",
                    choices=["auto", "mm", "cm", "m", "in", "ft", "pt",
                             "unitless"],
                    help="unita' di misura del DWG (auto = rileva formato "
                         "foglio A0-A4/ANSI e usa mm/in reali)")
    ap.add_argument("--no-text", action="store_true",
                    help="non importare il testo")
    ap.add_argument("--no-images", action="store_true",
                    help="non importare le immagini")
    ap.add_argument("--fills", default="solid", choices=["solid", "none"],
                    help="gestione dei riempimenti")
    ap.add_argument("--separate", action="store_true",
                    help="un file DXF per pagina")
    ap.add_argument("--no-dwg", action="store_true",
                    help="non convertire in DWG binario (solo DXF)")

    args = ap.parse_args(argv)

    if not os.path.exists(args.input):
        print(f"Errore: file non trovato: {args.input}", file=sys.stderr)
        return 1

    opts = Options(
        input_pdf=args.input,
        output=args.output,
        pages=args.pages,
        units=args.units,
        text=not args.no_text,
        images=not args.no_images,
        fills=args.fills,
        separate_files=args.separate,
        make_dwg=not args.no_dwg,
    )

    print(f"Converto: {args.input}")
    out = convert(opts)

    s = opts.stats
    print()
    print("=== Risultato ===")
    for f in out.split("; "):
        print(f"  file: {f}")
    print(f"  foglio: {s.get('formato_foglio','?')} | unita': {s.get('unita','?')}")
    print(f"  pagine convertite: {', '.join(str(p) for p in s.get('pagine', []))}")
    print(f"  cerchi: {s.get('cerchi',0)} | archi: {s.get('archi',0)} | "
          f"polilinee: {s.get('polilinee',0)}")
    print(f"  riempimenti: {s.get('riempimenti',0)} | testi: {s.get('testi',0)} | "
          f"immagini: {s.get('immagini',0)}")
    if "dwg_skipped" in s:
        print(f"  nota: {s['dwg_skipped']} — installalo per ottenere .dwg "
              f"binario (https://www.opendesign.com/guestfile/oda-file-converter)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
