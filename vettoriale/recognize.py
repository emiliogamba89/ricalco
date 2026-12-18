"""
recognize.py — Riconoscimento geometrico: il cuore della qualita'.

Trasforma i path grezzi del PDF in entita' CAD pulite:
- Bézier concatenate con curvatura costante  -> CIRCLE / ARC veri
- profili misti linea+arco                   -> LWPOLYLINE con BULGE (nativo)
- segmenti spezzettati collineari            -> polilinee semplificate
- segmenti collegati con stesse proprieta'   -> un'unica polilinea

E' esattamente cio' che distingue i convertitori scadenti (tante LINE
spezzettate) da quelli buoni: entita' native e modificabili.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .geom import (Arc, Circle, Polyline, Pt, ang_span, arc_angles,
                   dedupe_points, fit_circle, flatten_bezier, path_arc_sweep,
                   simplify_polyline, try_arc_from_points)
from .extract import RawElem, RawPath

# tolleranze (frazione della dimensione pagina, in unita' CAD)
_TOL_FIT = 2.0e-4       # fitting arco/cerchio
_TOL_SNAP = 1.0e-4      # unione endpoint
_TOL_SIMPLIFY = 5.0e-5  # semplificazione vertici
_FLATTEN_TOL = 3.0e-5   # campionamento Bézier


@dataclass
class Chain:
    """Sequenza di elementi collegati (un subpath) con proprieta' penna."""
    elems: List[RawElem]
    closed: bool
    props: dict = field(default_factory=dict)


# -------------------------------------------------------------- subpaths ----

def _strip_return_loops(elems: List[RawElem]) -> List[RawElem]:
    """
    Rimuove i segmenti che ripercorrono esattamente all'indietro il
    precedente (writer che emettono A->B->A come subpath 'chiuso').
    Converte i loop degeneri in catene aperte, cosi' il merge puo' fonderli.
    """
    if not elems:
        return elems
    out: List[RawElem] = []
    for el in elems:
        if el.kind == "l" and out and out[-1].kind == "l":
            a1, a2 = out[-1].pts
            b1, b2 = el.pts
            if (math.hypot(a1[0] - b2[0], a1[1] - b2[1]) < 1e-9 and
                    math.hypot(a2[0] - b1[0], a2[1] - b1[1]) < 1e-9):
                continue  # segmento di ritorno identico: scarta
        out.append(el)
    return out


def _split_subpaths(path: RawPath) -> List[List[RawElem]]:
    """Divide gli elementi in subpath concatenati (gap = nuovo subpath)."""
    subs: List[List[RawElem]] = []
    cur: List[RawElem] = []
    endp: Optional[Pt] = None
    for el in path.elems:
        start = el.pts[0]
        if cur and endp is not None and math.hypot(
                start[0] - endp[0], start[1] - endp[1]) > 1e-9:
            subs.append(cur)
            cur = []
        cur.append(el)
        endp = el.pts[-1]
    if cur:
        subs.append(cur)
    return subs


def _elem_pts(el: RawElem, tol: float) -> List[Pt]:
    """Punti campionati di un elemento, inclusi entrambi gli estremi."""
    if el.kind == "l":
        return [el.pts[0], el.pts[1]]
    p0, p1, p2, p3 = el.pts
    return [p0] + flatten_bezier(p0, p1, p2, p3, tol)


def _closed_span(pts: List[Pt], center: Pt) -> float:
    """Ampiezza angolare totale percorsa da un contorno chiuso (0..2pi)."""
    prev = math.atan2(pts[0][1] - center[1], pts[0][0] - center[0])
    total = 0.0
    for p in pts[1:]:
        cur = math.atan2(p[1] - center[1], p[0] - center[0])
        d = cur - prev
        while d > math.pi:
            d -= 2 * math.pi
        while d < -math.pi:
            d += 2 * math.pi
        total += d
        prev = cur
    return min(abs(total), 2 * math.pi + 1e-9)


def _is_geometrically_closed(pts: List[Pt], tol: float) -> bool:
    return (len(pts) >= 3 and math.hypot(pts[0][0] - pts[-1][0],
                                         pts[0][1] - pts[-1][1]) <= tol)


def _collinear_pts(pts: List[Pt], tol: float) -> bool:
    if len(pts) < 3:
        return True
    # per contorni chiusi pts[0]==pts[-1]: usa un riferimento non degenere
    a = pts[0]
    b = pts[-1]
    if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-9:
        b = pts[len(pts) // 2]
    ux, uy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(ux, uy)
    if n < 1e-12:
        return True
    for (x, y) in pts[1:-1]:
        if abs((x - a[0]) * uy - (y - a[1]) * ux) / n > tol:
            return False
    return True


# ------------------------------------------------------- runs e riconosci --

@dataclass
class _Run:
    is_curve: bool
    pts: List[Pt]           # punti campionati (con estremi)


def _runs_of(elems: Sequence[RawElem], tol: float) -> List[_Run]:
    runs: List[_Run] = []
    for el in elems:
        pts = _elem_pts(el, tol)
        is_curve = el.kind == "c"
        if runs and runs[-1].is_curve == is_curve:
            runs[-1].pts.extend(pts[1:])
        else:
            runs.append(_Run(is_curve=is_curve, pts=pts))
    return runs


def _arc_bulge(pts: List[Pt], tol: float) -> Optional[float]:
    """
    Se i punti del run giacciono su un arco, ritorna il bulge DXF
    (tan(sweep/4), positivo = CCW) relativo agli estremi pts[0]..pts[-1].
    """
    if len(pts) < 4:
        return None
    arc = try_arc_from_points(pts, tol)
    if arc is None:
        return None
    sweep = ang_span(arc.start_angle, arc.end_angle)
    if sweep < 0.02:
        return None
    # il bulge di un arco CCW e' positivo
    return math.tan(sweep / 4.0)


def _full_arc(pts: List[Pt], tol: float) -> Optional[Arc]:
    arc = try_arc_from_points(pts, tol)
    if arc is None:
        return None
    if ang_span(arc.start_angle, arc.end_angle) < 0.02:
        return None
    return arc


# --------------------------------------------------- emissione da subpath --

def _densify_for_fit(pts: List[Pt], closed: bool) -> List[Pt]:
    """
    Densifica i lati di un contorno poligonale per il fit circolare:
    i soli vertici di un quadrato giacciono sulla circonferenza
    circoscritta (falsi positivi); i punti medi dei lati no.
    """
    out: List[Pt] = []
    n = len(pts)
    segs = range(n) if closed else range(n - 1)
    for i in segs:
        a = pts[i]
        b = pts[(i + 1) % n]
        out.append(a)
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if d < 1e-12:
            continue
        # punti intermedi: ~8 per lato proporzionali (max 16)
        k = max(2, min(16, int(d / max(1e-9, _fit_step(pts)))) )
        for j in range(1, k):
            t = j / k
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    if not closed and pts:
        out.append(pts[-1])
    return out


def _fit_step(pts: List[Pt]) -> float:
    """Passo di campionamento proporzionale alla dimensione del contorno."""
    if not pts:
        return 1.0
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
    return max(diag / 24.0, 1e-12)


def _emit(elems: List[RawElem], closed: bool, props: dict,
          tol_fit: float, tol_simp: float, tol_flat: float) -> List[tuple]:
    """
    Converte un subpath in entita'. Ritorna lista di (entita',).
    """
    all_pts: List[Pt] = []
    for el in elems:
        all_pts.extend(_elem_pts(el, tol_flat))
    all_pts = dedupe_points(all_pts, tol_fit * 0.1)

    geo_closed = _is_geometrically_closed(all_pts, tol_fit)
    is_closed = closed or geo_closed

    # --- caso 1: contorno chiuso su cerchio -> CIRCLE
    if is_closed and not _collinear_pts(all_pts, tol_fit):
        fit_pts = _densify_for_fit(all_pts, True)
        fit = fit_circle(fit_pts)
        if fit is not None:
            (cx, cy), r, _rms = fit
            maxdev = max(abs(math.hypot(x - cx, y - cy) - r)
                         for (x, y) in fit_pts)
            span = _closed_span(fit_pts, (cx, cy))
            if maxdev <= tol_fit and span > 2 * math.pi - 1e-3 and r > tol_fit:
                return [(Circle(center=(cx, cy), radius=r, props=props),)]

    # --- caso 2: subpath tutto-curvo e aperto -> ARC singolo
    runs = _runs_of(elems, tol_flat)
    only_curves = all(r.is_curve for r in runs) and len(elems) > 0
    if only_curves and not is_closed and len(all_pts) >= 4:
        arc = _full_arc(all_pts, tol_fit)
        if arc is not None:
            arc.props = props
            return [(arc,)]

    # --- caso 3: polilinea con bulge per i run curvi
    verts: List[Pt] = []
    bulges: List[float] = []

    def push(p: Pt, b: float = 0.0):
        if verts and math.hypot(p[0] - verts[-1][0], p[1] - verts[-1][1]) < 1e-9:
            if b != 0.0 and bulges:
                bulges[-1] = b
            return
        verts.append(p)
        bulges.append(b)

    for run in runs:
        if run.is_curve and len(run.pts) >= 4:
            b = _arc_bulge(run.pts, tol_fit)
            if b is not None:
                push(run.pts[0], b)
                push(run.pts[-1], 0.0)
                continue
            # curva non riconducibile ad arco: campiona
            simp = simplify_polyline(dedupe_points(run.pts, tol_simp), tol_simp)
            for p in simp:
                push(p, 0.0)
        else:
            simp = simplify_polyline(dedupe_points(run.pts, tol_simp), tol_simp)
            for p in simp:
                push(p, 0.0)

    if len(verts) < 2:
        return []
    # contorno chiuso ma degenere (2 vertici distinti = linea avanti-indietro)
    if is_closed and len(verts) == 2 and _collinear_pts(verts + [verts[0]], tol_fit):
        is_closed = False

    has_bulge = any(abs(b) > 1e-9 for b in bulges)
    # evita il vertice di chiusura duplicato (= primo punto)
    if is_closed and math.hypot(verts[0][0] - verts[-1][0],
                                verts[0][1] - verts[-1][1]) < 1e-9:
        verts = verts[:-1]
        bulges = bulges[:-1]
        if len(verts) < 2:
            return []
    pl = Polyline(points=verts, closed=is_closed,
                  bulges=bulges if has_bulge else None, props=props)
    return [(pl,)]


# ------------------------------------------------- fusione polilinee global --

class _SnapGrid:
    """Hash spaziale sugli endpoint per unire catene."""

    def __init__(self, cell: float):
        self.cell = max(cell, 1e-12)
        self.d: Dict[Tuple[int, int], List[int]] = {}

    def _key(self, p: Pt) -> Tuple[int, int]:
        return (int(math.floor(p[0] / self.cell)), int(math.floor(p[1] / self.cell)))

    def add(self, idx: int, p: Pt):
        kx, ky = self._key(p)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                self.d.setdefault((kx + dx, ky + dy), []).append(idx)

    def near(self, p: Pt) -> List[int]:
        kx, ky = self._key(p)
        out: List[int] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                out.extend(self.d.get((kx + dx, ky + dy), []))
        return out


def merge_line_chains(chains: List[Chain], snap: float) -> List[Chain]:
    """
    Unisce catene APERTE di sole linee con endpoint coincidenti e stesse
    proprieta' (trasforma mille segmentetti in contorni continui).
    Implementazione O(n): union-find sugli endpoint quantizzati +
    ricostruzione dei percorsi. Le catene con curve non vengono toccate.
    """
    from collections import defaultdict

    lines_only: List[Chain] = []
    others: List[Chain] = []
    for ch in chains:
        if (not ch.closed and ch.elems and
                all(e.kind == "l" for e in ch.elems)):
            lines_only.append(ch)
        else:
            others.append(ch)
    if not lines_only:
        return others

    # --- raggruppa per proprieta' di penna (fondibili solo tra uguali)
    groups: Dict[tuple, List[int]] = defaultdict(list)
    for i, ch in enumerate(lines_only):
        groups[(ch.props.get("aci"), ch.props.get("lw"),
                ch.props.get("lt"), ch.props.get("layer"))].append(i)

    q = 1.0 / max(snap, 1e-12)   # quantizzazione endpoint

    def _nkey(p: Pt) -> Tuple[int, int]:
        return (int(round(p[0] * q)), int(round(p[1] * q)))

    def _endpoints(ch: Chain) -> Tuple[Pt, Pt]:
        return ch.elems[0].pts[0], ch.elems[-1].pts[-1]

    merged: List[Chain] = []

    for _key, idxs in groups.items():
        # nodi = endpoint quantizzati; adiacenza catena<->nodo
        node_ids: Dict[Tuple[int, int], int] = {}

        def node_of(p: Pt) -> int:
            k = _nkey(p)
            if k not in node_ids:
                node_ids[k] = len(node_ids)
            return node_ids[k]

        # grafo: nodo -> catene incidenti (indici globali delle catene)
        adj: Dict[int, List[int]] = defaultdict(list)
        chain_nodes: Dict[int, Tuple[int, int]] = {}
        for i in idxs:
            a, b = _endpoints(lines_only[i])
            na, nb = node_of(a), node_of(b)
            chain_nodes[i] = (na, nb)
            adj[na].append(i)
            if nb != na:
                adj[nb].append(i)

        used = set()

        def _chain_points(ch: Chain, forward: bool) -> List[Pt]:
            if forward:
                return [e.pts[0] for e in ch.elems] + [ch.elems[-1].pts[1]]
            return ([e.pts[1] for e in reversed(ch.elems)] +
                    [ch.elems[0].pts[0]])

        def _walk(start: int) -> List[List[Pt]]:
            """Percorre i cammini dal nodo start consumando le catene;
            spezza il percorso sugli incroci (grado > 2)."""
            paths: List[List[Pt]] = []
            cur_pts: Optional[List[Pt]] = None
            cur = start
            while True:
                avail = [c for c in adj.get(cur, []) if c not in used]
                if not avail:
                    break
                c = avail[0]
                used.add(c)
                na, nb = chain_nodes[c]
                other = nb if na == cur else na
                forward = (na == cur)
                pts = _chain_points(lines_only[c], forward)
                if cur_pts is None:
                    cur_pts = list(pts)
                else:
                    cur_pts.extend(pts[1:])
                cur = other
                if len(adj.get(cur, [])) > 2:
                    # incrocio: chiude il percorso corrente, riparte da cur
                    paths.append(cur_pts)
                    cur_pts = None
            if cur_pts:
                paths.append(cur_pts)
            return [p for p in paths if len(p) >= 2]

        # nodi di partenza: prima gli estremi (grado 1), poi gli incroci,
        # poi qualsiasi nodo per i cicli rimasti
        starts: List[int] = []
        for n, inc in adj.items():
            if len(inc) == 1:
                starts.append(n)
        for n, inc in adj.items():
            if len(inc) > 2:
                starts.append(n)
        for n in adj:
            starts.append(n)

        results: List[List[Pt]] = []
        for s in starts:
            if any(c not in used for c in adj.get(s, [])):
                results.extend(_walk(s))

        # catene mai raggiunte (sicurezza)
        for i in idxs:
            if i not in used:
                used.add(i)
                results.append(_chain_points(lines_only[i], True))

        props = lines_only[idxs[0]].props
        for pts in results:
            if len(pts) < 2:
                continue
            elems = [RawElem("l", [pts[k], pts[k + 1]])
                     for k in range(len(pts) - 1)]
            # contorno che si richiude su se stesso?
            closed = (len(pts) >= 3 and math.hypot(
                pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= snap)
            merged.append(Chain(elems=elems, closed=closed, props=props))

    return others + merged


# ---------------------------------------------------------------- pipeline --

@dataclass
class FillGroup:
    """Regione riempita: boundary multipli uniti in un solo HATCH."""
    boundaries: List[List[Pt]]
    color_key: object = None
    props: dict = field(default_factory=dict)


@dataclass
class Recognized:
    circles: List[Circle]
    arcs: List[Arc]
    polylines: List[Polyline]
    fills: List[FillGroup]      # regioni riempite (hatch solid)

    def count(self) -> Tuple[int, int, int, int]:
        return len(self.circles), len(self.arcs), len(self.polylines), len(self.fills)


def recognize(raw_page, props_of_path) -> Recognized:
    """
    props_of_path: callable(RawPath) -> dict con chiavi per il writer:
      aci, true_rgb (opt), lw, lt, layer, fill_aci, fill_rgb, skip
    """
    page_ref = min(raw_page.width, raw_page.height) or 1.0
    tol_fit = max(page_ref * _TOL_FIT, 1e-9)
    tol_snap = max(page_ref * _TOL_SNAP, 1e-9)
    tol_simp = max(page_ref * _TOL_SIMPLIFY, 1e-9)
    flatten_tol = max(page_ref * _FLATTEN_TOL, 1e-9)

    circles: List[Circle] = []
    arcs: List[Arc] = []
    polys: List[Polyline] = []
    fill_regions: List[Tuple[Tuple[float, float, float, float],
                             List[Pt], object, dict]] = []
    chains: List[Chain] = []

    for path in raw_page.paths:
        props = props_of_path(path)
        if props.get("skip"):
            continue
        fill = path.fill
        color = path.color
        for sub in _split_subpaths(path):
            if not sub:
                continue
            # loop andata-ritorno -> catena aperta (fondibile nel merge)
            stripped = _strip_return_loops(sub)
            if stripped != sub:
                sub = stripped
            # primo giro: punti grezzi per capire se e' chiuso
            probe = [p for el in sub for p in
                     ([el.pts[0], el.pts[-1]] if el.kind == "l"
                      else _elem_pts(el, flatten_tol))]
            closed = (path.closed and len(sub) == len(path.elems)) or \
                _is_geometrically_closed(probe, tol_snap)

            if fill is not None:
                # regione riempita: campiona il contorno chiuso
                all_pts = [p for el in sub for p in _elem_pts(el, flatten_tol)]
                all_pts = dedupe_points(all_pts, tol_simp)
                area = _poly_area(all_pts)
                xs = [p[0] for p in all_pts]
                ys = [p[1] for p in all_pts]
                diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
                closed_ok = (len(all_pts) >= 3 and
                             _is_geometrically_closed(all_pts, tol_simp))
                # striscia scanline corta e sottile -> riempimento (hull);
                # tratto lungo e sottile -> linea reale, va' emessa
                is_strip = closed_ok and diag < 2.5 and area > 0.01
                if closed_ok and area > 0.01:
                    simp = simplify_polyline(all_pts, tol_simp)
                    if len(simp) >= 3:
                        bb = (min(xs), min(ys), max(xs), max(ys))
                        key = (props.get("fill_aci"), props.get("fill_rgb"))
                        fill_regions.append((bb, simp, key, props))
                if not is_strip and color is not None:
                    chains.append(Chain(elems=list(sub), closed=closed,
                                        props=props))
                continue

            if color is not None:
                chains.append(Chain(elems=list(sub), closed=closed,
                                    props=props))

    # Non fondiamo catene: ogni tratto del PDF resta una polilinea propria,
    # cosi' nessuna linea reale viene assorbita/perduta.
    chains = chains

    # --- unione delle strisce di riempimento adiacenti nello stesso gruppo
    fills = _merge_fill_regions(fill_regions, max(tol_snap, tol_simp))

    for ch in chains:
        ents = _emit(ch.elems, ch.closed, ch.props,
                     tol_fit, tol_simp, flatten_tol)
        for (ent,) in ents:
            if isinstance(ent, Circle):
                circles.append(ent)
            elif isinstance(ent, Arc):
                arcs.append(ent)
            else:
                polys.append(ent)

    # dedup: stesse polilinee ripetute (i PDF duplicano i tracciati)
    # Niente dedup: duplicati in DXF sono innocui (sovrapposizione), mentre
    # rimuoverli puo' cancellare linee reali che condividono vertici.
    # Il rumore scanline gia' va' soppresso in estrazione.
    clean = list(polys)

    return Recognized(circles=circles, arcs=arcs, polylines=clean, fills=fills)


def _poly_area(pts: List[Pt]) -> float:
    """Area (shoelace) di un poligono chiuso."""
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2.0


def _seg_intersect(p1, p2, p3, p4) -> bool:
    """True se i segmenti p1-p2 e p3-p4 si intersecano (borde esclusi)."""
    def cross(o, a, b):
        return (a[0]-o[0])*(b[1]-o[1]) - (a[1]-o[1])*(b[0]-o[0])
    d1 = cross(p3, p4, p1)
    d2 = cross(p3, p4, p2)
    d3 = cross(p1, p2, p3)
    d4 = cross(p1, p2, p4)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return True
    return False


def _self_intersects(pts: List[Pt]) -> bool:
    """True se il poligono chiuso ha spigoli non adiacenti che si cruzano."""
    n = len(pts)
    if n < 4:
        return False
    edges = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            # salta spigoli adiacenti (condividono un vertice)
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _seg_intersect(edges[i][0], edges[i][1], edges[j][0], edges[j][1]):
                return True
    return False


def _convex_hull(pts: List[Pt]) -> List[Pt]:
    """Monotone chain: hull in ordine antiorario, senza duplicati."""
    pts = sorted(set(pts))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0]-o[0])*(b[1]-o[1]) - (a[1]-o[1])*(b[0]-o[0])

    lower: List[Pt] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: List[Pt] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _union_boundaries(polys: List[List[Pt]]) -> List[List[Pt]]:
    """
    Unione esatta (shapely) di una lista di poligoni (strisce scanline):
    restituisce gli anelli (esterno + buchi) del risultato, cosi' il
    riempimento conserva la forma vera (anche concava) invece di un hull.
    """
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
    except Exception:
        return []
    geoms = []
    for pts in polys:
        if len(pts) < 3:
            continue
        try:
            g = Polygon(pts)
            if not g.is_valid:
                g = g.buffer(0)
            if g.is_empty or g.area <= 1e-9:
                continue
            geoms.append(g)
        except Exception:
            continue
    if not geoms:
        return []
    try:
        u = unary_union(geoms)
    except Exception:
        return []
    rings: List[List[Pt]] = []

    def add(p):
        ext = [(x, y) for x, y in p.exterior.coords]
        if ext and ext[0] == ext[-1]:
            ext = ext[:-1]
        if len(ext) >= 3:
            rings.append(ext)
        for i in p.interiors:
            hole = [(x, y) for x, y in i.coords]
            if hole and hole[0] == hole[-1]:
                hole = hole[:-1]
            if len(hole) >= 3:
                rings.append(hole)

    if u.geom_type == "Polygon":
        add(u)
    elif u.geom_type == "MultiPolygon":
        for g in u.geoms:
            add(g)
    return rings


def _merge_fill_regions(regions, margin):
    """
    Le strisce scanline sono riempimenti decorativi: invece di emettere ogni
    striscia (che produce streaks/even-odd), le raggruppo per colore e
    prossimita' e sostituisco ogni gruppo con un unico HATCH sul convex hull
    del gruppo -> tinta uniforme e pulita come nel PDF.
    """
    from collections import defaultdict
    from itertools import combinations

    # --- dedup delle regioni identiche (stesso colore, bbox coincidenti)
    def _area(pts):
        return _poly_area(pts)

    def _dup_bb(bb_a, bb_b):
        ax0, ay0, ax1, ay1 = bb_a
        bx0, by0, bx1, by1 = bb_b
        ox = min(ax1, bx1) - max(ax0, bx0)
        oy = min(ay1, by1) - max(ay0, by0)
        if ox <= 0 or oy <= 0:
            return False
        wa, ha = ax1 - ax0, ay1 - ay0
        wb, hb = bx1 - bx0, by1 - by0
        if min(wa, wb) <= 0 or min(ha, hb) <= 0:
            return False
        return (ox / min(wa, wb) > 0.8) and (oy / min(ha, hb) > 0.8)

    cell = max(margin * 4.0, 1e-9)
    grid = defaultdict(list)
    for i, (bb, _p, key, _pr) in enumerate(regions):
        x0, y0, x1, y1 = bb
        for gx in range(int(x0 // cell), int(x1 // cell) + 1):
            for gy in range(int(y0 // cell), int(y1 // cell) + 1):
                grid[(gx, gy)].append(i)

    dropped = set()
    for idxs in grid.values():
        if len(idxs) < 2:
            continue
        for a, b in combinations(idxs, 2):
            if a in dropped or b in dropped:
                continue
            if regions[a][2] != regions[b][2]:
                continue
            if _dup_bb(regions[a][0], regions[b][0]):
                if _area(regions[a][1]) >= _area(regions[b][1]):
                    dropped.add(b)
                else:
                    dropped.add(a)

    regions = [r for k, r in enumerate(regions) if k not in dropped]

    # --- clustering per colore + prossimita' (bbox entro margin)
    n = len(regions)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    grid2 = defaultdict(list)
    for i, (bb, _p, _k, _pr) in enumerate(regions):
        x0, y0, x1, y1 = bb
        for gx in range(int(x0 // cell), int(x1 // cell) + 1):
            for gy in range(int(y0 // cell), int(y1 // cell) + 1):
                grid2[(gx, gy)].append(i)

    seen = set()
    for idxs in grid2.values():
        if len(idxs) < 2:
            continue
        for a, b in combinations(idxs, 2):
            if (a, b) in seen:
                continue
            seen.add((a, b))
            if regions[a][2] != regions[b][2]:
                continue
            (ax0, ay0, ax1, ay1) = regions[a][0]
            (bx0, by0, bx1, by1) = regions[b][0]
            close = not (ax1 + margin < bx0 or bx1 + margin < ax0 or
                         ay1 + margin < by0 or by1 + margin < ay0)
            if close:
                union(a, b)

    groups = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)

    out = []
    for members in groups.values():
        # cluster di strisce sottili (scanline) -> convex hull uniforme;
        # altrimenti (regione singola/concava) mantieni i poligoni originali
        strip_like = len(members) >= 4
        if strip_like:
            cx0 = min(regions[i][0][0] for i in members)
            cy0 = min(regions[i][0][1] for i in members)
            cx1 = max(regions[i][0][2] for i in members)
            cy1 = max(regions[i][0][3] for i in members)
            cl_min = min(cx1 - cx0, cy1 - cy0)
            for i in members:
                bb = regions[i][0]
                thin = min(bb[2] - bb[0], bb[3] - bb[1])
                if thin > 0.5 * cl_min:
                    strip_like = False
                    break
        if strip_like:
            polys = [regions[i][1] for i in members
                     if _poly_area(regions[i][1]) >= 0.03]
            if not polys:
                polys = [regions[i][1] for i in members]
            rings = _union_boundaries(polys)
            if rings:
                out.append(FillGroup(boundaries=rings,
                                     color_key=regions[members[0]][2],
                                     props=regions[members[0]][3]))
        else:
            for i in members:
                out.append(FillGroup(boundaries=[regions[i][1]],
                                     color_key=regions[i][2],
                                     props=regions[i][3]))
    return out
