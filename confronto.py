"""Confronto visivo: renderizza PDF originale e DXF convertito fianco a fianco."""
import sys

import fitz
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import ezdxf
from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend


def render_pdf(path, zoom=2.0):
    doc = fitz.open(path)
    pix = doc[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    png = pix.tobytes("png")
    doc.close()
    import io
    import matplotlib.image as mpimg
    return mpimg.imread(io.BytesIO(png))


def render_dxf(path):
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    fig = plt.figure()
    ax = fig.add_axes([0, 0, 1, 1])
    ctx = RenderContext(doc)
    backend = MatplotlibBackend(ax)
    Frontend(ctx, backend).draw_entities(msp)
    ax.set_aspect("equal")
    fig.canvas.draw()
    buf = fig.canvas.buffer_rgba()
    import numpy as np
    return np.asarray(buf)


if __name__ == "__main__":
    pdf = sys.argv[1] if len(sys.argv) > 1 else "test_input.pdf"
    dxf = sys.argv[2] if len(sys.argv) > 2 else "test_out.dxf"
    out = sys.argv[3] if len(sys.argv) > 3 else "confronto.png"

    fig, axes = plt.subplots(1, 2, figsize=(20, 10))

    img = render_pdf(pdf)
    axes[0].imshow(img)
    axes[0].set_title("PDF originale")
    axes[0].axis("off")

    dimg = render_dxf(dxf)
    axes[1].imshow(dimg)
    axes[1].set_title("DXF convertito (vettoriale)")
    axes[1].axis("off")

    plt.tight_layout()
    plt.savefig(out, dpi=120, bbox_inches="tight")
    print("Salvato:", out)
