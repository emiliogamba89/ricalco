#!/usr/bin/env python3
"""
ricalco — Convertitore PDF -> DXF/DWG vettoriale ad alta fedelta'.

Ricalca i disegni vettoriali da PDF in geometrie CAD native (polilinee,
archi, cerchi, testo editabile), senza rasterizzazione.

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

from ricalco import __version__, Options, convert, find_oda_converter
from ricalco.i18n import t, set_lang, get_lang, SUPPORTED

# ------------------------------------------------------------------ colori --

_USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(code: str, s: str) -> str:
    return f"\033[{code}m{s}\033[0m" if _USE_COLOR else s


def bold(s): return _c("1", s)
def dim(s):  return _c("2", s)
def green(s): return _c("32", s)
def cyan(s):  return _c("36", s)
def yellow(s): return _c("33", s)
def red(s):   return _c("31", s)

BANNER = r"""
   ___  _  __  _    ____    _    ____ ___
  | _ \/ |/ / | |  / ___|  / \  / ___|_ _|
  | | /| ' /  | | | |     / _ \| |    | |
  | |/| . \   | | | |___ / ___ \ |___  | |
  |_/ |_|\_\  |_|  \____/_/   \_\____|___|
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="ricalco",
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
    ap.add_argument("--version", action="version",
                    version=f"ricalco {__version__}")
    ap.add_argument("--lang", default=None, choices=list(SUPPORTED),
                    help="lingua dell'interfaccia (default: dal sistema)")
    ap.add_argument("-q", "--quiet", action="store_true",
                    help="output ridotto")

    args = ap.parse_args(argv)
    set_lang(args.lang)

    if not os.path.exists(args.input):
        print(t("err_no_file", p=args.input), file=sys.stderr)
        return 1

    if not args.quiet:
        print(cyan(BANNER))
        print(dim(f"  ricalco {__version__} — PDF -> DXF/DWG vettoriale\n"))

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

    if not args.quiet:
        print(dim(t("src")), bold(args.input))
    out = convert(opts)

    s = opts.stats
    if args.quiet:
        print(out)
        return 0

    print()
    print(green("✓ " + t("done")))
    print()
    for f in out.split("; "):
        print(f"  {dim(t('file'))}  {bold(f)}")
    print(f"  {dim(t('sheet'))} {s.get('formato_foglio','?')}  "
          f"{dim(t('units'))} {s.get('unita','?')}")
    print(f"  {dim(t('pages'))} {', '.join(str(p) for p in s.get('pagine', []))}")
    print()
    print(f"  {cyan(str(s.get('cerchi',0)))} {t('circles')}   "
          f"{cyan(str(s.get('archi',0)))} {t('arcs')}   "
          f"{cyan(str(s.get('polilinee',0)))} {t('polylines')}")
    print(f"  {cyan(str(s.get('riempimenti',0)))} {t('fills')}   "
          f"{cyan(str(s.get('testi',0)))} {t('texts')}   "
          f"{cyan(str(s.get('immagini',0)))} {t('images')}")
    if "dwg_skipped" in s:
        print(yellow(f"\n  nota: {s['dwg_skipped']} — " + t("oda_note")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())