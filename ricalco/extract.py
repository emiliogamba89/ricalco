"""
extract.py — Estrazione delle primitive dal PDF (niente rasterizzazione!).

Legge direttamente gli operatori vettoriali del content stream PDF tramite
PyMuPDF: path (linee, Bézier, rettangoli), testo (con font/size/rotazione),
immagini. Applica la trasformazione coordinate PDF -> CAD (flip Y + scala).

Questa e' la stessa strategia dei convertitori commerciali di qualita':
il PDF esportato da CAD contiene gia' la geometria, va solo interpretata.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import fitz  # PyMuPDF

from .geom import Pt, bezier_point

Pt3 = Tuple[float, float, float]  # (r, g, b) 0..1


# ------------------------------------------------------------------ dati --

@dataclass
class RawElem:
    kind: str                 # 'l' | 'c'
    pts: List[Pt]             # 'l': [p1,p2];  'c': [p0,p1,p2,p3]


@dataclass
class RawPath:
    elems: List[RawElem] = field(default_factory=list)
    color: Optional[Pt3] = None        # stroke RGB 0..1, None se non stroke
    fill: Optional[Pt3] = None
    width: float = 0.0                 # spessore penna in punti (0 = hairline)
    dashes: str = ""                   # pattern PDF "[3 2] 0"
    layer: Optional[str] = None        # nome OCG (layer PDF), se presente
    closed: bool = False


@dataclass
class RawText:
    insert: Pt                 # origine baseline (CAD, y-up)
    text: str
    height: float              # in unita' CAD
    rotation: float            # radianti CCW (CAD)
    font: str
    color: Tuple[int, int, int]
    bold: bool = False
    italic: bool = False
    cap_ratio: float = 0.72    # cap-height / em (per TEXT height AutoCAD)


@dataclass
class RawImage:
    origin: Pt                 # angolo (0,0) immagine in CAD
    uvec: Pt                   # vettore lato 'larghezza' in unita' CAD
    vvec: Pt                   # vettore lato 'altezza' in unita' CAD
    xref: int
    width_px: int
    height_px: int
    inline_bbox: Optional[Tuple[float, float, float, float]] = None


@dataclass
class RawPage:
    number: int
    width: float               # unita' CAD
    height: float
    paths: List[RawPath] = field(default_factory=list)
    texts: List[RawText] = field(default_factory=list)
    images: List[RawImage] = field(default_factory=list)


# ---------------------------------------------------- trasformazione coord --

class Xform:
    """PDF (punti, y-down, origine top-left) -> CAD (unita', y-up)."""

    def __init__(self, page_height_pt: float, scale: float,
                 offset_x: float = 0.0, offset_y: float = 0.0):
        self.h = page_height_pt
        self.s = scale
        self.ox = offset_x
        self.oy = offset_y

    def pt(self, p: Tuple[float, float]) -> Pt:
        return ((p[0]) * self.s + self.ox,
                (self.h - p[1]) * self.s + self.oy)

    def pt_y(self, y: float) -> float:
        return (self.h - y) * self.s + self.oy

    def angle(self, theta_pdf: float) -> float:
        """Angolo in coordinate PDF y-down -> radianti CCW in CAD y-up."""
        return -theta_pdf

    def vec(self, v: Tuple[float, float]) -> Pt:
        """Vettore (differenza): flip y e scala, senza offset."""
        return (v[0] * self.s, -v[1] * self.s)


# ---------------------------------------------------------------- estrazio --

def _color_int_to_rgb(c: int) -> Tuple[int, int, int]:
    return ((c >> 16) & 255, (c >> 8) & 255, c & 255)


def _ref_of(value: str) -> int:
    """'28 0 R' -> 28"""
    m = re.match(r"(\d+)\s+0\s+R", (value or "").strip())
    return int(m.group(1)) if m else 0


def _clean_font_key(fontname: str) -> str:
    """Toglie il prefisso subset 'AAAAAL+'."""
    return (fontname or "").split("+")[-1].strip()


def _font_cap_ratios(doc: "fitz.Document", page) -> dict:
    """
    Cap-height/em per ogni font della pagina, dai FontDescriptor
    embedded nel PDF. In AutoCAD l'altezza TEXT e' l'altezza delle
    maiuscole: serve il rapporto reale del font, non la size nominale.
    """
    out: dict = {}
    try:
        fonts = page.get_fonts(full=True)
    except Exception:
        return out
    for f in fonts:
        xref, _ext, ftype, basefont, name, _enc = f[:6]
        fd = 0
        v = doc.xref_get_key(xref, "FontDescriptor")
        if v and v[0] == "xref":
            fd = _ref_of(v[1])
        if not fd and ftype == "Type0":
            dv = doc.xref_get_key(xref, "DescendantFonts")
            if dv and dv[0] == "array":
                m = re.search(r"(\d+)\s+0\s+R", dv[1])
                if m:
                    df = int(m.group(1))
                    v = doc.xref_get_key(df, "FontDescriptor")
                    if v and v[0] == "xref":
                        fd = _ref_of(v[1])
        ratio = None
        if fd:
            ch = doc.xref_get_key(fd, "CapHeight")
            asc = doc.xref_get_key(fd, "Ascent")
            if ch and ch[0] in ("int", "float"):
                cap = float(ch[1])
                ratio = cap / (2048.0 if cap > 1200 else 1000.0)
            elif asc and asc[0] in ("int", "float"):
                a = float(asc[1])
                ratio = (a / (2048.0 if a > 1200 else 1000.0)) * 0.83
        if ratio:
            for k in (basefont, name):
                if k:
                    out[_clean_font_key(k)] = ratio
    return out


def _sanitize_layer(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    # nome layer DXF: niente caratteri proibiti
    bad = set('<>/\\":;?*|=`')
    clean = "".join(ch if ch not in bad and ord(ch) < 128 else "_" for ch in name)
    clean = clean.strip().strip("-")[:255]
    return clean or None


def extract_page(doc: "fitz.Document", page_index: int, xform: Xform,
                 want_text: bool = True, want_images: bool = True) -> RawPage:
    page: "fitz.Page" = doc[page_index]
    r = page.rect
    raw = RawPage(number=page_index + 1,
                  width=r.width * xform.s, height=r.height * xform.s)

    # ---------------------------------------------------------- path vett.
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []

    for d in drawings:
        color = d.get("color")
        fill = d.get("fill")
        # i path fill-only senza contorno valido vengono gestiti come riempimenti
        if color is None and fill is None:
            continue
        width = d.get("width") or 0.0
        dashes = d.get("dashes") or ""
        if dashes in ("[] 0", "None", "[None] 0"):
            dashes = ""
        layer = _sanitize_layer(d.get("layer"))
        closed = bool(d.get("closePath"))

        p = RawPath(color=color, fill=fill, width=width,
                    dashes=dashes, layer=layer, closed=closed)
        cur: Optional[Pt] = None

        for item in d["items"]:
            op = item[0]
            if op == "l":
                p1, p2 = xform.pt(item[1]), xform.pt(item[2])
                p.elems.append(RawElem("l", [p1, p2]))
                cur = p2
            elif op == "c":
                q0, q1, q2, q3 = item[1], item[2], item[3], item[4]
                # i punti di controllo vanno trasformati singolarmente
                pts = [xform.pt(q0), xform.pt(q1), xform.pt(q2), xform.pt(q3)]
                p.elems.append(RawElem("c", pts))
                cur = pts[-1]
            elif op == "re":
                rect = item[1]
                x0, y0 = xform.pt((rect.x0, rect.y0))
                x1, y1 = xform.pt((rect.x1, rect.y1))
                # in CAD y-up: bottom-left e top-right
                bl = (min(x0, x1), min(y0, y1))
                tr = (max(x0, x1), max(y0, y1))
                br = (tr[0], bl[1])
                tl = (bl[0], tr[1])
                p.elems.append(RawElem("l", [bl, br]))
                p.elems.append(RawElem("l", [br, tr]))
                p.elems.append(RawElem("l", [tr, tl]))
                p.elems.append(RawElem("l", [tl, bl]))
                p.closed = True
                cur = bl
            elif op == "qu":
                # quadrilateral (riempimenti complessi): approssima con polilinea
                quad = item[1]
                pts = [xform.pt((quad.ul.x, quad.ul.y)),
                       xform.pt((quad.ur.x, quad.ur.y)),
                       xform.pt((quad.lr.x, quad.lr.y)),
                       xform.pt((quad.ll.x, quad.ll.y))]
                for i in range(4):
                    p.elems.append(RawElem("l", [pts[i], pts[(i + 1) % 4]]))
                p.closed = True
        if p.elems:
            raw.paths.append(p)

    # ---------------------------------------------------------- testo
    if want_text:
        try:
            td = page.get_text("dict")
        except Exception:
            td = {"blocks": []}
        font_caps = _font_cap_ratios(doc, page)
        for block in td.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                dirv = line.get("dir", (1.0, 0.0)) or (1.0, 0.0)
                theta = math.atan2(dirv[1], dirv[0])
                rot = xform.angle(theta)

                # unisci span sulla stessa baseline con proprieta' simili
                groups: List[List[dict]] = []
                for sp in spans:
                    if groups:
                        prev = groups[-1][-1]
                        if (abs(prev["size"] - sp["size"]) < 0.02 * max(sp["size"], 1e-6)
                                and prev["font"] == sp["font"]
                                and prev["color"] == sp["color"]):
                            groups[-1].append(sp)
                            continue
                    groups.append([sp])

                for grp in groups:
                    # ricostruisci la stringa con spazi in base ai gap
                    txt = ""
                    prev_end: Optional[float] = None
                    for sp in grp:
                        b = sp["bbox"]
                        if prev_end is not None:
                            gap = b[0] - prev_end
                            if gap > 0.25 * sp["size"] and not sp["text"].startswith(" "):
                                txt += " "
                        txt += sp["text"]
                        prev_end = b[2]
                    txt = txt.rstrip()
                    if not txt.strip():
                        continue
                    sp0 = grp[0]
                    insert = xform.pt(sp0["origin"])
                    h_pt = sp0["size"]
                    cap_ratio = font_caps.get(_clean_font_key(sp0["font"]), 0.72)

                    # per testo ruotato, l'origine resta l'inizio baseline
                    raw.texts.append(RawText(
                        insert=insert,
                        text=txt,
                        height=h_pt * xform.s,
                        rotation=rot,
                        font=sp0["font"],
                        color=_color_int_to_rgb(sp0.get("color", 0)),
                        italic=bool(sp0.get("flags", 0) & 2),
                        bold=bool(sp0.get("flags", 0) & 16),
                        cap_ratio=cap_ratio,
                    ))

    # ---------------------------------------------------------- immagini
    if want_images:
        try:
            infos = page.get_image_info(xrefs=True)
        except Exception:
            infos = []
        for info in infos:
            xref = info.get("xref", 0)
            tr = info.get("transform")
            if tr is None:
                continue
            a, b, c, d, e, f = tr
            inline_bbox = None
            if xref > 0:
                try:
                    pix = fitz.Pixmap(doc, xref)
                    wpx, hpx = pix.width, pix.height
                    pix = None
                except Exception:
                    continue
            else:
                # immagine inline (firme grafometriche, loghi): senza xref;
                # si renderizzera' la regione dal PDF come fallback
                bb = info.get("bbox")
                if not bb:
                    continue
                inline_bbox = (bb[0], bb[1], bb[2], bb[3])
                sx = max(abs(a), 0.1)
                sy = max(abs(d), 0.1)
                wpx = max(1, int(round((bb[2] - bb[0]) * sx)))
                hpx = max(1, int(round((bb[3] - bb[1]) * sy)))
            origin = xform.pt((e, f))
            u = xform.vec((a, b))
            v = xform.vec((c, d))
            raw.images.append(RawImage(origin=origin, uvec=u, vvec=v,
                                       xref=xref, width_px=wpx, height_px=hpx,
                                       inline_bbox=inline_bbox))

    return raw
