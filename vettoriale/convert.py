"""
convert.py — Pipeline completa PDF -> DXF (e opzionalmente DWG via ODA).

Strategia (identica ai convertitori commerciali di qualita'):
1. interpreta le primitive vettoriali del PDF (nessuna rasterizzazione)
2. riconosce cerchi/archi con fitting geometrico
3. fonde i segmenti in polilinee, semplifica i vertici
4. ricrea testo editabile, layer per colore, linetype e lineweight
5. riposiziona le immagini native
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import fitz  # PyMuPDF
import ezdxf

from .aci import layer_name_for_aci, rgb_to_aci
from .extract import RawPage, Xform, extract_page
from .geom import ImageRef, Text
from .recognize import Recognized, recognize
from .writer import DxfWriter, lw_from_pt

# ------------------------------------------------------------------ config --

UNITS = {
    "unitless": 0, "in": 1, "ft": 2, "mi": 3, "mm": 4,
    "cm": 5, "m": 6, "km": 7, "pt": 0,
}

# fattore: 1 punto PDF -> unita' di output
_PT_PER_MM = 72.0 / 25.4
_UNIT_SCALE = {
    "mm": 25.4 / 72.0, "cm": 2.54 / 72.0, "m": 0.0254 / 72.0,
    "in": 1.0 / 72.0, "ft": 1.0 / 864.0, "pt": 1.0, "unitless": 1.0,
}

# formati foglio in punti (portrait e landscape), tolleranza 3 pt
_SHEET_FORMATS = [
    # (nome, w_pt, h_pt, unita')
    ("A0", 3370.0, 2384.0, "mm"), ("A1", 2384.0, 1684.0, "mm"),
    ("A2", 1684.0, 1191.0, "mm"), ("A3", 1191.0, 842.0, "mm"),
    ("A4", 842.0, 595.0, "mm"),
    ("ANSI_B", 1224.0, 792.0, "in"), ("ANSI_C", 1584.0, 1224.0, "in"),
    ("ANSI_D", 2448.0, 1584.0, "in"), ("ANSI_E", 3168.0, 2448.0, "in"),
    ("Letter", 612.0, 792.0, "in"), ("Legal", 612.0, 1008.0, "in"),
    ("ANSI_A", 792.0, 612.0, "in"),
]


@dataclass
class Options:
    input_pdf: str
    output: str = ""                       # .dxf (o .dwg se ODA disponibile)
    pages: str = "all"                     # "all", "1", "1,3,5-8"
    units: str = "auto"                    # auto|mm|cm|m|in|ft|pt|unitless
    text: bool = True
    images: bool = True
    fills: str = "solid"                   # solid|none
    separate_files: bool = False
    make_dwg: bool = True                  # usa ODA File Converter se trovato
    page_gap_ratio: float = 0.08           # gap tra pagine in model space
    stats: dict = field(default_factory=dict)


# ------------------------------------------------------------ utilita' ------

def parse_pages(spec: str, total: int) -> List[int]:
    if not spec or spec.lower() in ("all", "*"):
        return list(range(total))
    out: set = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out.update(range(max(1, a), min(total, b) + 1))
        elif part.isdigit():
            v = int(part)
            if 1 <= v <= total:
                out.add(v - 1)
    return sorted(out)


def detect_sheet_unit(doc: "fitz.Document") -> Tuple[str, float, str]:
    """Ritorna (unita', scala pt->unita', nome formato) dal primo foglio."""
    if not doc.page_count:
        return "unitless", 1.0, "?"
    r = doc[0].rect
    w, h = max(r.width, r.height), min(r.width, r.height)
    for (name, fw, fh, unit) in _SHEET_FORMATS:
        if abs(w - fw) <= 3.0 and abs(h - fh) <= 3.0:
            return unit, _UNIT_SCALE[unit], name
    # fallback: nessun formato noto -> unitless 1:1
    return "unitless", 1.0, "custom"


# -------------------------------------------------- proprieta' dei path -----

def _mk_props(path, unit_scale: float, writer: DxfWriter) -> dict:
    color = path.color
    fill = path.fill
    layer = path.layer  # layer OCG del PDF, se presente
    aci = 7
    true_rgb = None
    fill_aci = None
    fill_rgb = None

    if color is not None:
        aci, needs_true = rgb_to_aci(*color)
        if needs_true:
            true_rgb = tuple(int(round(c * 255)) for c in color)
        if not layer:
            layer = layer_name_for_aci(aci)
    if fill is not None:
        fill_aci, _ = rgb_to_aci(*fill)
        fill_rgb = tuple(int(round(c * 255)) for c in fill)
        if not layer:
            layer = layer_name_for_aci(fill_aci)
    else:
        layer = layer or "0"

    lw = lw_from_pt(path.width)
    lt = writer.pdf_dashes_to_linetype(path.dashes, unit_scale)
    if lt == "ByLayer":
        lt = None
    return {
        "aci": aci if color is not None else None,
        "true_rgb": true_rgb if color is not None else None,
        "lw": lw,
        "lt": lt,
        "layer": layer,
        "fill_aci": fill_aci,
        "fill_rgb": fill_rgb,
        "skip": color is None and fill is None,
    }


# ---------------------------------------------------------- ODA -> DWG ------

_ODA_DIRS = [
    r"C:\Program Files\ODA",
    r"C:\Program Files (x86)\ODA",
]


def find_oda_converter() -> Optional[str]:
    exe = shutil.which("ODAFileConverter")
    if exe:
        return exe
    for base in _ODA_DIRS:
        if not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for f in files:
                if f.lower() == "odafileconverter.exe":
                    return os.path.join(root, f)
    return None


def dxf_to_dwg(dxf_path: str, oda_exe: Optional[str] = None) -> Optional[str]:
    """Converte DXF in DWG binario tramite ODA File Converter (gratis)."""
    if oda_exe is None:
        oda_exe = find_oda_converter()
        if oda_exe is None:
            return None
    dxf_path = os.path.abspath(dxf_path)
    out_dir = os.path.dirname(dxf_path)
    with tempfile.TemporaryDirectory() as tmp:
        # ODA converte tutti i file di una cartella: copia isolata
        shutil.copy(dxf_path, os.path.join(tmp, os.path.basename(dxf_path)))
        try:
            subprocess.run(
                [oda_exe, tmp, out_dir, "AC1032", "DWG", "0", "1",
                 os.path.basename(dxf_path)],
                check=True, capture_output=True, timeout=180,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            return None
    dwg = os.path.splitext(dxf_path)[0] + ".dwg"
    return dwg if os.path.exists(dwg) else None


# ---------------------------------------------------------------- pipeline --

def convert(opts: Options) -> str:
    src = os.path.abspath(opts.input_pdf)
    if not os.path.exists(src):
        raise FileNotFoundError(f"File non trovato: {src}")

    base_out = os.path.abspath(opts.output or
                               os.path.splitext(src)[0] + ".dxf")
    if not base_out.lower().endswith((".dxf", ".dwg")):
        base_out += ".dxf"
    want_binary = base_out.lower().endswith(".dwg") and opts.make_dwg
    base_out = os.path.splitext(base_out)[0] + ".dxf"

    doc = fitz.open(src)

    # unita' e scala
    if opts.units and opts.units != "auto" and opts.units in _UNIT_SCALE:
        unit = opts.units
        scale = _UNIT_SCALE[unit]
        sheet = "custom"
    else:
        unit, scale, sheet = detect_sheet_unit(doc)
        opts.units = unit

    page_indices = parse_pages(opts.pages, doc.page_count)
    if not page_indices:
        raise ValueError("Nessuna pagina selezionata valida.")

    stats = {"unita": unit, "formato_foglio": sheet, "pagine": [],
             "cerchi": 0, "archi": 0, "polilinee": 0, "riempimenti": 0,
             "testi": 0, "immagini": 0}
    opts.stats = stats

    out_files: List[str] = []

    if opts.separate_files:
        groups: List[Tuple[str, List[int]]] = [
            (f"{base_out[:-4]}_p{idx + 1}.dxf", [idx]) for idx in page_indices]
    else:
        groups = [(base_out, page_indices)]

    img_dir = os.path.join(os.path.dirname(base_out) or ".",
                           os.path.splitext(os.path.basename(base_out))[0] + "_img")
    os.makedirs(img_dir, exist_ok=True)

    for out_path, idxs in groups:
        writer = DxfWriter(UNITS.get(unit, 0))
        off_x = 0.0

        for idx in idxs:
            page = doc[idx]
            r = page.rect
            gap = (r.width * scale) * opts.page_gap_ratio
            xf = Xform(page_height_pt=r.height, scale=scale,
                       offset_x=off_x, offset_y=0.0)

            raw: RawPage = extract_page(doc, idx, xf,
                                        want_text=opts.text,
                                        want_images=opts.images)
            rec: Recognized = recognize(raw, lambda p: _mk_props(p, scale, writer))

            writer.ensure_layer("Testo", aci=7)
            if not opts.separate_files:
                writer.ensure_layer("0", aci=7)

            for c in rec.circles:
                writer.ensure_layer(c.props["layer"], aci=c.props["aci"] or 7)
                writer.add_circle(c)
            for a in rec.arcs:
                writer.ensure_layer(a.props["layer"], aci=a.props["aci"] or 7)
                writer.add_arc(a)
            for pl in rec.polylines:
                writer.ensure_layer(pl.props["layer"], aci=pl.props["aci"] or 7)
                writer.add_polyline(pl)

            if opts.fills == "solid":
                for fg in rec.fills:
                    writer.add_solid_fill_group(fg)
                    stats["riempimenti"] += 1

            for rt in raw.texts:
                aci, needs = rgb_to_aci(rt.color[0] / 255, rt.color[1] / 255,
                                        rt.color[2] / 255)
                t = Text(insert=rt.insert, text=rt.text,
                         height=rt.height * getattr(rt, "cap_ratio", 0.72),
                         rotation=rt.rotation, font=rt.font,
                         color=aci, bold=rt.bold, italic=rt.italic)
                if needs:
                    t.true_rgb = tuple(rt.color)
                t.layer = "Testo"
                writer.add_text(t)
                stats["testi"] += 1

            for ri in raw.images:
                if ri.inline_bbox is not None:
                    # immagine inline (senza xref): renderizza la regione
                    # dal PDF alla risoluzione nativa stimata
                    key = (idx, tuple(round(v, 2) for v in ri.inline_bbox))
                    png = os.path.join(img_dir, f"img_inline_{key[0]}_{abs(hash(key)) & 0xffff:x}.png")
                    if not os.path.exists(png):
                        try:
                            clip = fitz.Rect(*ri.inline_bbox)
                            zoom = max(ri.width_px / max(clip.width, 1e-6),
                                       ri.height_px / max(clip.height, 1e-6), 1.0)
                            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom),
                                                  clip=clip)
                            pix.save(png)
                            pix = None
                        except Exception:
                            continue
                    idef = writer.add_image_def(abs(hash(key)) & 0xffffff, png,
                                                ri.width_px, ri.height_px)
                    writer.add_image(idef, ri.origin, ri.uvec, ri.vvec)
                    stats["immagini"] += 1
                    continue
                png = os.path.join(img_dir, f"img_{ri.xref}.png")
                if not os.path.exists(png):
                    try:
                        pix = fitz.Pixmap(doc, ri.xref)
                        if pix.colorspace and pix.colorspace.n > 3:
                            pix = fitz.Pixmap(fitz.csRGB, pix)
                        if pix.alpha:
                            pix = fitz.Pixmap(pix, 0)
                        pix.save(png)
                        pix = None
                    except Exception:
                        continue
                idef = writer.add_image_def(ri.xref, png, ri.width_px,
                                            ri.height_px)
                writer.add_image(idef, ri.origin, ri.uvec, ri.vvec)
                stats["immagini"] += 1

            stats["pagine"].append(idx + 1)
            stats["cerchi"] += len(rec.circles)
            stats["archi"] += len(rec.arcs)
            stats["polilinee"] += len(rec.polylines)

            off_x += r.width * scale + gap

        writer.save(out_path)
        out_files.append(out_path)

    doc.close()

    # conversione binaria DWG se richiesto e possibile
    if want_binary:
        oda = find_oda_converter()
        results = []
        for f in out_files:
            dwg = dxf_to_dwg(f, oda)
            results.append(dwg or f)
        if all(r and r.lower().endswith(".dwg") for r in results):
            return results[0] if len(results) == 1 else "; ".join(results)
        # ODA assente: restituisce i DXF
        opts.stats["dwg_skipped"] = "ODA File Converter non trovato"

    return out_files[0] if len(out_files) == 1 else "; ".join(out_files)
