"""
writer.py — Scrittura del file DXF (ezdxf) con entita' native AutoCAD.

- LWPOLYLINE per i contorni (con lineweight/linetype/color ACI)
- CIRCLE / ARC veri riconosciuti dal fitting
- TEXT editabili con stili font TrueType
- HATCH solid per i riempimenti
- IMAGE con matrice di posizionamento fedele al PDF
"""
from __future__ import annotations

import math
import os
from typing import Dict, List, Optional, Tuple

import ezdxf
from ezdxf.enums import TextEntityAlignment

from .aci import aci_rgb, layer_name_for_aci, rgb_to_aci
from .geom import Arc, Circle, ImageRef, Polyline, Text
from .geom import ang_normalize

# lineweight valide DXF in centesimi di mm
_LW_VALID = [0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80,
             90, 100, 106, 120, 140, 158, 200, 211]

PT_TO_MM = 25.4 / 72.0

# mapping font PDF -> file TrueType (Windows standard; fallback Standard)
_FONT_MAP = {
    "arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "helvetica": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "times": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "timesnewroman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "courier": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "couriernew": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
    "tahoma": ("tahoma.ttf", "tahomabd.ttf", "tahoma.ttf", "tahomabd.ttf"),
    "verdana": ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf"),
    "segoeui": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
    "sansserif": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "serif": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "monospace": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "monospaced": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "isocp": ("isocp.shx", "isocp.shx", "isocpi.shx", "isocp.shx"),
    "isocpeu": ("isocpeu.shx", "isocpeu.shx", "isocpeui.shx", "isocpeu.shx"),
    "romans": ("romans.shx", "romans.shx", "romans.shx", "romans.shx"),
    "txt": "txt.shx",
    "simplex": ("simplex.shx", "simplex.shx", "simplex.shx", "simplex.shx"),
    # sostituti tipici dei driver di stampa PDF
    "generic": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "opensans": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "dejavusans": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "liberationsans": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
}


def clean_font_name(font: str) -> str:
    f = font or ""
    # toglie suffissi tipo "MT", "PS", subset prefix "ABCDEF+"
    if "+" in f:
        f = f.split("+", 1)[1]
    for suf in ("MT", "PS", "PSMT", "Oblique", "Regular", "Bold", "Italic"):
        if f.endswith(suf) and len(f) > len(suf):
            f = f[: -len(suf)].rstrip("-")
    return f.strip() or "Arial"


def font_file_for(font: str, bold: bool, italic: bool) -> str:
    base = clean_font_name(font).lower().replace(" ", "")
    entry = _FONT_MAP.get(base)
    if isinstance(entry, str):
        entry = (entry,) * 4
    if entry is None:
        # prova corrispondenza parziale
        for k, v in _FONT_MAP.items():
            if k in base:
                entry = v if isinstance(v, tuple) else (v,) * 4
                break
    if entry is None:
        return ""
    idx = (1 if bold else 0) + (2 if italic else 0)
    return entry[min(idx, len(entry) - 1)]


def _round_lw(mm100: float) -> int:
    if mm100 <= 0:
        return 0
    best = min(_LW_VALID[1:], key=lambda v: abs(v - mm100))
    return best


def lw_from_pt(width_pt: float) -> int:
    return _round_lw(width_pt * PT_TO_MM * 100.0)


# ------------------------------------------------------------------ writer --

class DxfWriter:
    def __init__(self, units_code: int = 4):
        self.doc = ezdxf.new("R2018", setup=True)
        self.doc.header["$INSUNITS"] = units_code
        self.msp = self.doc.modelspace()
        self._styles: set = set()
        self._linetypes: Dict[str, Tuple] = {}
        self._layers: set = set()
        self._image_defs: Dict[int, object] = {}

    # ---------------------------------------------------- layer / linetype

    def ensure_layer(self, name: str, aci: int = 7, lw: int = -1):
        if name in self._layers or name in self.doc.layers:
            return
        self.doc.layers.add(name, color=aci, lineweight=lw)
        self._layers.add(name)

    def ensure_linetype(self, name: str, pattern: List[float]):
        if name in self._linetypes or name in self.doc.linetypes:
            return name
        try:
            self.doc.linetypes.add(name, pattern=pattern,
                                   description=f"PDF {name}")
            self._linetypes[name] = tuple(pattern)
        except Exception:
            return "ByLayer"
        return name

    def pdf_dashes_to_linetype(self, dashes: str, scale: float) -> str:
        """'[3 2] 0' -> linetype con elementi in unita' CAD."""
        if not dashes or dashes in ("[] 0", "[None] 0", "None"):
            return "ByLayer"
        s = dashes.strip()
        if not s.startswith("["):
            return "ByLayer"
        inner = s[1:].split("]")[0]
        try:
            vals = [float(v) for v in inner.replace(",", " ").split()]
        except ValueError:
            return "ByLayer"
        vals = [abs(v) for v in vals if abs(v) > 1e-9]
        if not vals:
            return "ByLayer"
        if len(vals) == 1:
            vals = vals * 2
        elems = [v * scale for v in vals]
        name = "D_" + "_".join(f"{v:g}" for v in vals).replace(".", "p")
        total = sum(elems)
        return self.ensure_linetype(name, [total] + elems)

    # --------------------------------------------------------- text style

    def ensure_text_style(self, font: str, bold: bool, italic: bool) -> str:
        base = clean_font_name(font)
        style = base.replace(" ", "_")
        if bold:
            style += "_B"
        if italic:
            style += "_I"
        if style in self._styles or style in self.doc.styles:
            return style
        ffile = font_file_for(font, bold, italic)
        try:
            if ffile:
                self.doc.styles.add(style, font=ffile)
            else:
                self.doc.styles.add(style)
        except Exception:
            return "Standard"
        self._styles.add(style)
        return style

    # ------------------------------------------------------------ entities

    def _common_attribs(self, props: dict) -> dict:
        att = {"layer": props.get("layer", "0")}
        aci = props.get("aci", 7)
        if aci and aci > 0:
            att["color"] = aci
        rgb = props.get("true_rgb")
        if rgb:
            att["true_color"] = int(rgb[0]) << 16 | int(rgb[1]) << 8 | int(rgb[2])
        lw = props.get("lw", -1)
        if lw is not None and lw >= 0:
            att["lineweight"] = lw
        lt = props.get("lt", "ByLayer")
        if lt and lt != "ByLayer":
            att["linetype"] = lt
        return att

    def add_polyline(self, pl: Polyline):
        att = self._common_attribs(pl.props)
        pts = [(p[0], p[1]) for p in pl.points]
        if len(pts) < 2:
            return
        closed = pl.closed and math.hypot(
            pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e9
        if pl.bulges and len(pl.bulges) == len(pts):
            # formato (x, y, start_width, end_width, bulge) -> archi nativi
            data = [(pts[i][0], pts[i][1], 0.0, 0.0, pl.bulges[i])
                    for i in range(len(pts))]
            self.msp.add_lwpolyline(data, close=closed, dxfattribs=att,
                                    format="xyseb")
        else:
            self.msp.add_lwpolyline(pts, close=closed, dxfattribs=att,
                                    format="xy")

    def add_circle(self, c: Circle):
        att = self._common_attribs(c.props)
        self.msp.add_circle(center=(c.center[0], c.center[1]),
                            radius=c.radius, dxfattribs=att)

    def add_arc(self, a: Arc):
        att = self._common_attribs(a.props)
        self.msp.add_arc(center=(a.center[0], a.center[1]), radius=a.radius,
                         start_angle=math.degrees(a.start_angle),
                         end_angle=math.degrees(a.end_angle),
                         dxfattribs=att)

    def add_text(self, t: Text):
        style = self.ensure_text_style(t.font, t.bold, t.italic)
        att = {"layer": getattr(t, "layer", "Testo")}
        if t.color is not None:
            att["color"] = t.color
        trgb = getattr(t, "true_rgb", None)
        if trgb:
            att["true_color"] = int(trgb[0]) << 16 | int(trgb[1]) << 8 | int(trgb[2])
        att.update({
            "style": style,
            "height": t.height,
            "rotation": math.degrees(t.rotation),
        })
        if t.oblique:
            att["oblique"] = t.oblique
        if t.width_factor != 1.0:
            att["width"] = t.width_factor
        txt = t.text.replace("\r", " ").replace("\n", " ")
        self.msp.add_text(txt, dxfattribs=att).set_placement(
            (t.insert[0], t.insert[1], 0))

    def add_solid_fill(self, boundary: List[Tuple[float, float]],
                       layer: str, aci: int, true_rgb=None):
        """Riempimento pieno (HATCH solid) per un contorno chiuso."""
        self.ensure_layer(layer, aci=aci)
        att = {"layer": layer}
        if true_rgb:
            att["true_color"] = int(true_rgb[0]) << 16 | int(true_rgb[1]) << 8 | int(true_rgb[2])
        else:
            att["color"] = aci
        try:
            hatch = self.msp.add_hatch(dxfattribs=att)
            hatch.set_solid_fill(aci, style=0)
            pts = [(p[0], p[1], 0) for p in boundary]
            hatch.paths.add_polyline_path(pts, is_closed=True)
        except Exception:
            pass

    def add_solid_fill_group(self, fg) -> int:
        """HATCH solid con boundary multipli (regione unita da strisce).
        I riempimenti vivono sempre su un layer dedicato 'RIEMPIMENTI'."""
        props = fg.props or {}
        layer = "RIEMPIMENTI"
        aci = props.get("fill_aci") or 8
        self.ensure_layer(layer, aci=aci)
        att = {"layer": layer}
        rgb = props.get("fill_rgb")
        if rgb:
            att["true_color"] = int(rgb[0]) << 16 | int(rgb[1]) << 8 | int(rgb[2])
        else:
            att["color"] = aci
        try:
            hatch = self.msp.add_hatch(dxfattribs=att)
            for b in fg.boundaries:
                pts = [(p[0], p[1], 0) for p in b]
                if len(pts) >= 3:
                    hatch.paths.add_polyline_path(pts, is_closed=True)
            if rgb:
                hatch.dxf.true_color = att["true_color"]
            else:
                hatch.set_solid_fill(aci, style=0)
            return len(fg.boundaries)
        except Exception:
            return 0

    # ------------------------------------------------------------- images

    def add_image_def(self, xref: int, png_path: str, w: int, h: int):
        if xref not in self._image_defs:
            rel = os.path.basename(png_path)
            self._image_defs[xref] = self.doc.add_image_def(
                rel, size_in_pixel=(w, h))
        return self._image_defs[xref]

    def add_image(self, image_def, origin, uvec, vvec):
        try:
            u_len = math.hypot(uvec[0], uvec[1])
            v_len = math.hypot(vvec[0], vvec[1])
            if u_len < 1e-9 or v_len < 1e-9:
                return
            img = self.msp.add_image(image_def, insert=(origin[0], origin[1], 0),
                                     size_in_units=(u_len, v_len))
            img.dxf.u_vec = (uvec[0], uvec[1], 0)
            img.dxf.v_vec = (vvec[0], vvec[1], 0)
        except Exception:
            pass

    # -------------------------------------------------------------- save

    def save(self, path: str):
        self.doc.saveas(path)
