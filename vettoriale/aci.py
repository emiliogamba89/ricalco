"""
aci.py — Palette colori AutoCAD (ACI, 256 colori indice) e matching RGB→ACI.

AutoCAD usava/usa colori indice: 1-9 base, 10-249 (24 tinte x 10 varianti),
250-255 grigi. Ricostruiamo la palette esatta algoritmicamente e facciamo
nearest-neighbor su distanza RGB per mappare i colori del PDF.
"""
from __future__ import annotations

import colorsys
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------- palette --

# varianti (saturazione, valore) per ogni decina ACI 10-249
_VARIANTS = [
    (1.00, 1.00), (0.50, 1.00), (1.00, 0.80), (0.50, 0.80),
    (1.00, 0.60), (0.50, 0.60), (1.00, 0.50), (0.60, 0.50),
    (1.00, 0.30), (0.50, 0.30),
]
_BASE = {
    1: (255, 0, 0), 2: (255, 255, 0), 3: (0, 255, 0), 4: (0, 255, 255),
    5: (0, 0, 255), 6: (255, 0, 255), 7: (255, 255, 255), 8: (128, 128, 128),
    9: (192, 192, 192),
}
_GRAY = {250: (51, 51, 51), 251: (80, 80, 80), 252: (128, 128, 128),
         253: (179, 179, 179), 254: (229, 229, 229), 255: (255, 255, 255)}


def _build_table() -> List[Tuple[int, int, int]]:
    table: List[Tuple[int, int, int]] = [(0, 0, 0)] * 256  # index 0 inutilizzato
    for i, rgb in _BASE.items():
        table[i] = rgb
    for aci in range(10, 250):
        hue_idx = (aci - 10) // 10
        var = (aci - 10) % 10
        h = hue_idx * 15.0 / 360.0
        s, v = _VARIANTS[var]
        r, g, b = colorsys.hsv_to_rgb(h, s, v)
        table[aci] = (round(r * 255), round(g * 255), round(b * 255))
    for i, rgb in _GRAY.items():
        table[i] = rgb
    return table


ACI_TABLE = _build_table()

# nomi dei colori base (per i layer)
_ACI_NAMES = {
    1: "Rosso", 2: "Giallo", 3: "Verde", 4: "Ciano", 5: "Blu", 6: "Magenta",
    7: "Bianco", 8: "Grigio", 9: "GrigioChiaro",
}


def aci_name(aci: int) -> str:
    """Nome leggibile per un indice ACI (usato per i nomi dei layer)."""
    if aci in _ACI_NAMES:
        return _ACI_NAMES[aci]
    if aci in (250, 251, 252, 253, 254):
        return f"Grigio{aci}"
    return f"ACI{aci:03d}"


def layer_name_for_aci(aci: int) -> str:
    """Nome del layer associato a un colore di penna (stile PDF import)."""
    return f"Colore_{aci:03d}_{aci_name(aci)}"


# ---------------------------------------------------------------- matching --

def rgb_to_aci(r: float, g: float, b: float) -> Tuple[int, bool]:
    """
    Converte RGB (0..1 o 0..255) nel più vicino colore ACI.
    Ritorna (aci, is_true_color_better). Se nessun ACI è abbastanza vicino,
    il chiamante puo' usare il true color RGB direttamente.
    """
    if r <= 1.0 and g <= 1.0 and b <= 1.0 and (r < 1.0 or g < 1.0 or b < 1.0):
        ri, gi, bi = round(r * 255), round(g * 255), round(b * 255)
    else:
        ri, gi, bi = round(r), round(g), round(b)

    # Convenzione CAD: il nero/grigio scuro della carta va in ACI 7, il
    # colore "carta" che AutoCAD inverte da solo (nero su fondo chiaro,
    # bianco su fondo scuro). Mapparlo su ACI 250-252 lo renderebbe
    # invisibile sui fondi scuri di default.
    if max(ri, gi, bi) <= 96:
        return 7, False

    best, best_d = 7, 1e9
    for aci in range(1, 256):
        cr, cg, cb = ACI_TABLE[aci]
        d = (ri - cr) ** 2 + (gi - cg) ** 2 + (bi - cb) ** 2
        if d < best_d:
            best, best_d = aci, d
    return best, best_d > 900  # distanza > ~30 per canale: true color utile


def aci_rgb(aci: int) -> Tuple[int, int, int]:
    return ACI_TABLE[max(1, min(255, aci))]
