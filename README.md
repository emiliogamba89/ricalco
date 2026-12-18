<div align="center">

🇬🇧 **English** · 🇮🇹 [Italiano](README.it.md)

# ricalco

**High-fidelity vector PDF → DXF/DWG converter**

*Traces vector drawings from PDFs into native CAD geometry — no rasterization.*

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![deps](https://img.shields.io/badge/deps-pymupdf%20·%20ezdxf%20·%20shapely-lightgrey)]()

</div>

---

Unlike converters that rasterize and re-trace, **ricalco** interprets the PDF's
vector primitives directly (segments, Bézier, text, images) and rebuilds them as
native CAD entities. The result is not a "photocopy" but a real, editable
drawing: lines, arcs, circles and text.

| PDF (content stream)            | → DXF (native entity)               |
|---------------------------------|-------------------------------------|
| connected segments              | `LWPOLYLINE` (fused, not fragmented)|
| constant-curvature Bézier      | true `CIRCLE` / `ARC` (least-squares fit) |
| line+arc profiles              | `LWPOLYLINE` with **bulge** (native arcs) |
| text with font/height/rotation | editable `TEXT`, TrueType styles    |
| stroke colors                  | AutoCAD **ACI** colors + layers     |
| pen widths                     | DXF `lineweight`                    |
| dash patterns                  | custom linetypes                    |
| fills (scanline strips)        | solid `HATCH` with exact union (shapely) |
| images                         | `IMAGE` with placement matrix       |

Plus:

- **real units**: detects the sheet format (A0–A4, ANSI, Letter) and sets real
  mm/inches (`$INSUNITS`);
- **multi-page**: pages side by side in model space (or separate files);
- **black → ACI 7**, the "paper" color AutoCAD inverts on light/dark backgrounds;
- no real stroke is ever lost: every stroke path becomes a polyline.

## Installation

```bash
pip install pymupdf ezdxf shapely        # base dependencies
pip install matplotlib                   # optional, for comparison rendering
```

For **binary DWG** output (optional) install
[ODA File Converter](https://www.opendesign.com/guestfile/oda-file-converter):
it is auto-detected and used to produce `.dwg`.

## Usage

### Command line

```bash
python cli.py drawing.pdf                  # -> drawing.dxf
python cli.py drawing.pdf -o drawing.dwg   # binary DWG (if ODA installed)
python cli.py drawing.pdf --pages 1,3-5 --units mm
python cli.py drawing.pdf --separate       # one file per page
python cli.py drawing.pdf --no-text --no-images
```

### GUI

```bash
python gui.py
```

### From Python

```python
from ricalco import Options, convert

out = convert(Options(
    input_pdf="drawing.pdf",
    output="drawing.dxf",
    pages="all",          # or "1,3-5"
    units="auto",         # auto detects the sheet format
))
```

## Limits (honest)

- Works with **vector PDFs** (exported/plotted from CAD). Scanned/raster PDFs
  contain no geometry: they would need vectorization+OCR (a different path,
  inevitably lower quality).
- Ellipses are approximated with high-density polylines.
- Outlined text (characters drawn as curves) comes out as geometry, not `TEXT`.

## Layout

```
ricalco/
  geom.py       math: Bézier, circle fit, bulge, simplification
  aci.py        256-color AutoCAD palette + RGB->ACI matching
  extract.py    primitive extraction from PDF + coordinate transform
  recognize.py  recognition: circles/arcs, fills (shapely union)
  writer.py     DXF writing: layers, linetypes, styles, entities
  convert.py    pipeline: units, multi-page, images, DWG via ODA
cli.py          command line
gui.py          graphical interface
confronto.py    side-by-side PDF vs DXF rendering (validation)
```

## License

MIT — see [LICENSE](LICENSE).