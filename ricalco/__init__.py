"""ricalco — convertitore PDF -> DXF/DWG vettoriale ad alta fedelta'.

Interpreta direttamente le primitive vettoriali del PDF (linee, curve
Bézier, testo, immagini) e le ricostruisce come entita' CAD native:
LWPOLYLINE, CIRCLE, ARC, TEXT, HATCH, IMAGE.
"""
__version__ = "1.0.0"

from .convert import Options, convert, find_oda_converter, dxf_to_dwg
from . import i18n

__all__ = ["Options", "convert", "find_oda_converter", "dxf_to_dwg",
           "i18n", "__version__"]
