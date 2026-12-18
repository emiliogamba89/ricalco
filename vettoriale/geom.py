"""
geom.py — Matematica geometrica: Bézier, fitting cerchi/archi, campionamento.

Questo modulo implementa il cuore della qualità della conversione:
- flattening adattivo delle curve Bézier
- riconoscimento di archi e cerchi dai punti campionati (fit ai minimi quadrati)
- primitive geometriche indipendenti dal formato
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

Pt = Tuple[float, float]


# ---------------------------------------------------------------- Bézier --

def bezier_point(p0: Pt, p1: Pt, p2: Pt, p3: Pt, t: float) -> Pt:
    """Punto su una curva di Bézier cubica."""
    u = 1.0 - t
    b0 = u * u * u
    b1 = 3.0 * u * u * t
    b2 = 3.0 * u * t * t
    b3 = t * t * t
    return (
        p0[0] * b0 + p1[0] * b1 + p2[0] * b2 + p3[0] * b3,
        p0[1] * b0 + p1[1] * b1 + p2[1] * b2 + p3[1] * b3,
    )


def bezier_tangent(p0: Pt, p1: Pt, p2: Pt, p3: Pt, t: float) -> Pt:
    """Tangente (normalizzata) di una Bézier cubica in t."""
    u = 1.0 - t
    d0 = 3.0 * u * u
    d1 = 6.0 * u * t
    d2 = 3.0 * t * t
    dx = (p1[0] - p0[0]) * d0 + (p2[0] - p1[0]) * d1 + (p3[0] - p2[0]) * d2
    dy = (p1[1] - p0[1]) * d0 + (p2[1] - p1[1]) * d1 + (p3[1] - p2[1]) * d2
    n = math.hypot(dx, dy)
    if n < 1e-12:
        return (1.0, 0.0)
    return (dx / n, dy / n)


def flatten_bezier(p0: Pt, p1: Pt, p2: Pt, p3: Pt, tol: float) -> List[Pt]:
    """
    Campiona una Bézier cubica con flattening adattivo (De Casteljau).
    Ritorna i punti interni (senza p0, con p3) con errore max ~ tol.
    """
    pts: List[Pt] = []

    def flat_enough(a: Pt, b: Pt, c: Pt, d: Pt) -> bool:
        # distanza dei punti di controllo intermedi dalla corda a-d
        ax, ay = a
        bx, by = b
        cx, cy = c
        dx_, dy_ = d
        ux, uy = dx_ - ax, dy_ - ay
        n = math.hypot(ux, uy)
        if n < 1e-12:
            return True
        ux, uy = ux / n, uy / n
        for (px, py) in ((bx, by), (cx, cy)):
            # distanza perpendicolare
            d = abs((px - ax) * uy - (py - ay) * ux)
            if d > tol:
                return False
        return True

    def recurse(a: Pt, b: Pt, c: Pt, d: Pt):
        if flat_enough(a, b, c, d):
            pts.append(d)
            return
        ab = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
        bc = ((b[0] + c[0]) * 0.5, (b[1] + c[1]) * 0.5)
        cd = ((c[0] + d[0]) * 0.5, (c[1] + d[1]) * 0.5)
        abc = ((ab[0] + bc[0]) * 0.5, (ab[1] + bc[1]) * 0.5)
        bcd = ((bc[0] + cd[0]) * 0.5, (bc[1] + cd[1]) * 0.5)
        m = ((abc[0] + bcd[0]) * 0.5, (abc[1] + bcd[1]) * 0.5)
        recurse(a, ab, abc, m)
        recurse(m, bcd, cd, d)

    recurse(p0, p1, p2, p3)
    return pts


# ------------------------------------------------------- Fit cerchio/arco --

def fit_circle(points: Sequence[Pt]) -> Optional[Tuple[Pt, float, float]]:
    """
    Fit circolare ai minimi quadrati (metodo di Kasa).
    Ritorna (centro, raggio, rms) oppure None se degenere.
    """
    n = len(points)
    if n < 3:
        return None
    sx = sy = sxx = syy = sxy = 0.0
    sx3 = sy3 = sx2y = sxy2 = 0.0
    for (x, y) in points:
        x2 = x * x
        y2 = y * y
        sx += x
        sy += y
        sxx += x2
        syy += y2
        sxy += x * y
        sx3 += x2 * x
        sy3 += y2 * y
        sx2y += x2 * y
        sxy2 += x * y2
    # Equazioni normali di Kasa per x^2 + y^2 + a x + b y + c = 0:
    # [ sxx sxy sx ] [a]   [-(sx3 + sxy2)]
    # [ sxy syy sy ] [b] = [-(sy3 + sx2y)]
    # [ sx  sy  n  ] [c]   [-(sxx + syy)]
    A = [
        [sxx, sxy, sx],
        [sxy, syy, sy],
        [sx, sy, float(n)],
    ]
    b = [-(sx3 + sxy2), -(sy3 + sx2y), -(sxx + syy)]
    try:
        a, bb, c = _solve3(A, b)
    except ZeroDivisionError:
        return None
    cx = -a / 2.0
    cy = -bb / 2.0
    rr = (a * a + bb * bb) / 4.0 - c
    if rr <= 1e-12:
        return None
    r = math.sqrt(rr)
    # errore rms
    s = 0.0
    for (x, y) in points:
        s += (math.hypot(x - cx, y - cy) - r) ** 2
    rms = math.sqrt(s / n)
    return (cx, cy), r, rms


def _solve3(A, b) -> Tuple[float, float, float]:
    """Risolve un sistema 3x3 con eliminazione di Gauss (pivot parziale)."""
    A = [row[:] + [bv] for row, bv in zip(A, b)]
    for i in range(3):
        # pivot
        piv = max(range(i, 3), key=lambda k: abs(A[k][i]))
        if abs(A[piv][i]) < 1e-12:
            raise ZeroDivisionError("matrice singolare")
        A[i], A[piv] = A[piv], A[i]
        for k in range(i + 1, 3):
            f = A[k][i] / A[i][i]
            for j in range(i, 4):
                A[k][j] -= f * A[i][j]
    x = [0.0, 0.0, 0.0]
    for i in (2, 1, 0):
        s = A[i][3] - sum(A[i][j] * x[j] for j in range(i + 1, 3))
        x[i] = s / A[i][i]
    return x[0], x[1], x[2]


def arc_angles(center: Pt, start: Pt, end: Pt, ccw: bool) -> Tuple[float, float]:
    """
    Angoli (radianti, CCW da +x) di inizio/fine di un arco che va da start a end
    nel verso indicato. L'arco CCW va da start_angle crescendo fino a end_angle;
    per CW gli angoli DWG si ottengono scambiando: l'arco DXF è sempre CCW,
    quindi un arco percorso CW da A a B = arco CCW da B ad A.
    """
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    a1 = math.atan2(end[1] - center[1], end[0] - center[0])
    if ccw:
        return a0, a1
    return a1, a0


def path_arc_sweep(pts: Sequence[Pt]) -> float:
    """
    Stima del verso di percorrenza (segno dell'area con segno / shoelace).
    > 0 → CCW, < 0 → CW.
    """
    s = 0.0
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        s += x0 * y1 - x1 * y0
    return s


def ang_normalize(a: float) -> float:
    while a < 0:
        a += 2.0 * math.pi
    while a >= 2.0 * math.pi:
        a -= 2.0 * math.pi
    return a


def ang_span(a0: float, a1: float) -> float:
    """Ampiezza dell'arco CCW da a0 a a1 (0..2pi)."""
    d = a1 - a0
    while d < 0:
        d += 2.0 * math.pi
    while d >= 2.0 * math.pi:
        d -= 2.0 * math.pi
    return d


# ------------------------------------------------------------ Primitive --

@dataclass
class Circle:
    center: Pt
    radius: float
    props: dict = field(default_factory=dict)


@dataclass
class Arc:
    center: Pt
    radius: float
    start_angle: float   # radianti, CCW
    end_angle: float
    props: dict = field(default_factory=dict)


@dataclass
class Polyline:
    points: List[Pt]
    closed: bool = False
    bulges: Optional[List[float]] = None   # bulge per vertice (arco nativo)
    props: dict = field(default_factory=dict)


@dataclass
class Text:
    insert: Pt
    text: str
    height: float
    rotation: float = 0.0  # radianti, CCW, in coordinate CAD (y-up)
    font: str = "Standard"
    color: Optional[int] = None
    width_factor: float = 1.0
    oblique: float = 0.0
    bold: bool = False
    italic: bool = False


@dataclass
class ImageRef:
    """Immagine da inserire: angolo origine + vettori u,v (colonna/colonna)."""
    origin: Pt
    uvec: Pt           # vettore lungo la larghezza (lunghezza = size in unità)
    vvec: Pt           # vettore lungo l'altezza
    image_path: str
    props: dict = field(default_factory=dict)


# ------------------------------------------------- Riconoscimento figure --

def _chord_dir(p0: Pt, p1: Pt) -> Pt:
    d = (p1[0] - p0[0], p1[1] - p0[1])
    n = math.hypot(*d)
    if n < 1e-12:
        return (1.0, 0.0)
    return (d[0] / n, d[1] / n)


def try_arc_from_points(pts: List[Pt], tol_abs: float, min_radius: float = 1e-6,
                        max_radius: float = 1e9) -> Optional[Arc]:
    """
    Se i punti giacciono su un cerchio (rms e max-dev entro tolleranza),
    restituisce un Arc. pts[0] e pts[-1] sono gli estremi.
    """
    if len(pts) < 4:
        return None
    fit = fit_circle(pts)
    if fit is None:
        return None
    (cx, cy), r, rms = fit
    if r < min_radius or r > max_radius:
        return None
    # deviazione massima (non solo rms) per evitare falsi positivi
    maxdev = 0.0
    for (x, y) in pts:
        maxdev = max(maxdev, abs(math.hypot(x - cx, y - cy) - r))
    if maxdev > tol_abs:
        return None
    ccw = path_arc_sweep(pts) > 0
    start, end = pts[0], pts[-1]
    a0, a1 = arc_angles((cx, cy), start, end, ccw)
    if not ccw:
        # arco percorso CW: in DXF è CCW da end a start
        a0, a1 = arc_angles((cx, cy), end, start, True)
    sweep = ang_span(a0, a1)
    if sweep < 1e-6 or sweep > 2 * math.pi - 1e-6:
        return None
    return Arc(center=(cx, cy), radius=r, start_angle=a0, end_angle=a1)


def polyline_is_closed(points: List[Pt], tol: float) -> bool:
    if len(points) < 3:
        return False
    return math.hypot(points[0][0] - points[-1][0], points[0][1] - points[-1][1]) <= tol


def dedupe_points(points: List[Pt], tol: float) -> List[Pt]:
    out: List[Pt] = []
    for p in points:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > tol:
            out.append(p)
    return out


def is_collinear(p0: Pt, p1: Pt, p2: Pt, tol: float) -> bool:
    """p1 sta sul segmento p0-p2 entro tol (perpendicolare)."""
    ux, uy = p2[0] - p0[0], p2[1] - p0[1]
    n = math.hypot(ux, uy)
    if n < 1e-12:
        return True
    d = abs((p1[0] - p0[0]) * uy - (p1[1] - p0[1]) * ux) / n
    return d <= tol


def simplify_polyline(points: List[Pt], tol: float) -> List[Pt]:
    """
    Semplifica una polilinea: rimuove i vertici ridondanti (segmenti
    spezzati che erano un'unica linea retta). Gestisce anche i contorni
    chiusi senza collassarli (bug classico: [A,B,A] -> [A]).
    """
    pts = dedupe_points(points, tol)
    if len(pts) < 3:
        return pts
    closed = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= tol
    core = pts[:-1] if closed else pts
    if len(core) < 2:
        return pts
    out = [core[0]]
    i = 0
    while i < len(core) - 1:
        # estende finche' il prossimo punto sta sulla retta core[i]->core[j]
        j = i + 1
        while j + 1 < len(core):
            if is_collinear(core[i], core[j + 1], core[j], tol):
                j += 1
            else:
                break
        out.append(core[j])
        i = j
    if closed:
        out.append(out[0])
    return out
