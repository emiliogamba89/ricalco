<div align="center">

# ricalco

**Convertitore PDF → DXF/DWG vettoriale ad alta fedeltà**

*Ricalca i disegni vettoriali da PDF in geometrie CAD native — senza rasterizzazione.*

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![deps](https://img.shields.io/badge/deps-pymupdf%20·%20ezdxf%20·%20shapely-lightgrey)]()

</div>

---

A differenza dei convertitori che rasterizzano e ri-tracciano, **ricalco** interpreta
direttamente le primitive vettoriali del PDF (segmenti, Bézier, testo, immagini) e le
ricostruisce come entità CAD native. Il risultato non è una "fotocopia" ma un disegno
vero: linee, archi, cerchi e testo **modificabili**.

| PDF (content stream)             | → DXF (entità native)                  |
|----------------------------------|----------------------------------------|
| segmenti collegati               | `LWPOLYLINE` (fuse, non spezzettate)   |
| Bézier a curvatura costante      | `CIRCLE` / `ARC` veri (fit min. quadrati) |
| profili linea+arco               | `LWPOLYLINE` con **bulge** (archi nativi) |
| testo con font/altezza/rotazione | `TEXT` editabili, stili TrueType       |
| colori stroke                    | colori **ACI** AutoCAD + layer         |
| spessori penna                   | `lineweight` DXF                       |
| dash pattern                     | linetype custom                        |
| riempimenti (strisce scanline)   | `HATCH` solid con unione esatta (shapely) |
| immagini                        | `IMAGE` con matrice di posizionamento  |

In più:

- **multilingua**: rileva la lingua dal sistema (it/en/fr/es/de); se non è
  supportata, usa inglese. Forzabile con `--lang`.
- **unità reali**: rileva il formato foglio (A0–A4, ANSI, Letter) e imposta mm/pollici reali (`$INSUNITS`);
- **multi-pagina**: pagine affiancate nel model space (o file separati);
- **nero → ACI 7**, il colore "carta" che AutoCAD inverte da solo su fondi chiari/scuri;
- nessun tratto reale viene perso: ogni path stroke diventa una polilinea.

## Installazione

```bash
pip install pymupdf ezdxf shapely        # dipendenze base
pip install matplotlib                   # opzionale, per il rendering di confronto
```

Per l'output **DWG binario** (opzionale) installa
[ODA File Converter](https://www.opendesign.com/guestfile/oda-file-converter):
viene rilevato automaticamente e usato per produrre `.dwg`.

## Uso

### Riga di comando

```bash
python cli.py disegno.pdf                  # -> disegno.dxf
python cli.py disegno.pdf -o disegno.dwg   # DWG binario (se ODA installato)
python cli.py disegno.pdf --pages 1,3-5 --units mm
python cli.py disegno.pdf --separate       # un file per pagina
python cli.py disegno.pdf --no-text --no-images
```

### GUI

```bash
python gui.py
```

### Da Python

```python
from ricalco import Options, convert

out = convert(Options(
    input_pdf="disegno.pdf",
    output="disegno.dxf",
    pages="all",          # o "1,3-5"
    units="auto",         # auto rileva il formato foglio
))
```

## Limiti (onesti)

- Funziona con **PDF vettoriali** (esportati/plottati da CAD). I PDF scansionati/raster
  non contengono geometria: servirebbe vettorizzazione+OCR (strada diversa, qualità
  inevitabilmente inferiore).
- Le ellissi sono approssimate con polilinee ad alta densità.
- Il testo vettorializzato (caratteri disegnati come curve) esce come geometria, non come `TEXT`.

## Struttura

```
ricalco/
  geom.py       matematica: Bézier, fit cerchio, bulge, semplificazione
  aci.py        palette 256 colori AutoCAD + matching RGB->ACI
  extract.py    estrazione primitive dal PDF + trasformazione coordinate
  recognize.py  riconoscimento: cerchi/archi, riempimenti (unione shapely)
  writer.py     scrittura DXF: layer, linetype, stili, entità
  convert.py    pipeline: unità, multi-pagina, immagini, DWG via ODA
cli.py          riga di comando
gui.py          interfaccia grafica
confronto.py    rendering affiancato PDF vs DXF (validazione)
```

## License

MIT — vedi [LICENSE](LICENSE).