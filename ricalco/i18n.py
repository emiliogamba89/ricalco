"""
i18n — localizzazione leggera (it/en/fr/es/de).

Rileva la lingua dal sistema operativo (env LANG/LC_*/locale) e sceglie la
traduzione; se la lingua di sistema non è tra quelle supportate, usa inglese.
"""
from __future__ import annotations

import os

SUPPORTED = ("it", "en", "fr", "es", "de")
DEFAULT = "en"

_lang = DEFAULT

STRINGS = {
    # ---- CLI / generici
    "app_desc": {
        "it": "Converte PDF vettoriali in DXF/DWG con entita' CAD native.",
        "en": "Converts vector PDFs to DXF/DWG with native CAD entities.",
        "fr": "Convertit des PDF vectoriels en DXF/DWG avec des entites' CAD natives.",
        "es": "Convierte PDF vectoriales a DXF/DWG con entidades CAD nativas.",
        "de": "Konvertiert Vektor-PDFs in DXF/DWG mit nativen CAD-Entitaeten.",
    },
    "err_no_file": {
        "it": "Errore: file non trovato: {p}",
        "en": "Error: file not found: {p}",
        "fr": "Erreur : fichier introuvable : {p}",
        "es": "Error: archivo no encontrado: {p}",
        "de": "Fehler: Datei nicht gefunden: {p}",
    },
    "src": {"it": "sorgente", "en": "source", "fr": "source", "es": "origen", "de": "quelle"},
    "done": {
        "it": "conversione completata", "en": "conversion complete",
        "fr": "conversion terminee", "es": "conversion completada",
        "de": "Konvertierung abgeschlossen",
    },
    "file": {"it": "file", "en": "file", "fr": "fichier", "es": "archivo", "de": "datei"},
    "sheet": {"it": "foglio", "en": "sheet", "fr": "feuille", "es": "hoja", "de": "blatt"},
    "units": {"it": "unita", "en": "units", "fr": "unites", "es": "unidades", "de": "einheiten"},
    "pages": {"it": "pagine", "en": "pages", "fr": "pages", "es": "paginas", "de": "seiten"},
    "circles": {"it": "cerchi", "en": "circles", "fr": "cercles", "es": "circulos", "de": "kreise"},
    "arcs": {"it": "archi", "en": "arcs", "fr": "arcs", "es": "arcos", "de": "bogen"},
    "polylines": {"it": "polilinee", "en": "polylines", "fr": "polylignes", "es": "polilneas", "de": "polylinien"},
    "fills": {"it": "riempimenti", "en": "fills", "fr": "remplissages", "es": "rellenos", "de": "fullungen"},
    "texts": {"it": "testi", "en": "texts", "fr": "textes", "es": "textos", "de": "texte"},
    "images": {"it": "immagini", "en": "images", "fr": "images", "es": "imagenes", "de": "bilder"},
    "oda_note": {
        "it": "installa ODA File Converter per il .dwg binario",
        "en": "install ODA File Converter for binary .dwg",
        "fr": "installez ODA File Converter pour le .dwg binaire",
        "es": "instale ODA File Converter para .dwg binario",
        "de": "ODA File Converter fuer binaeres .dwg installieren",
    },
    "oda_detected": {
        "it": "ODA File Converter rilevato: verra' prodotto il DWG binario.",
        "en": "ODA File Converter detected: binary DWG will be produced.",
        "fr": "ODA File Converter detecte : le DWG binaire sera produit.",
        "es": "ODA File Converter detectado: se producira el DWG binario.",
        "de": "ODA File Converter erkannt: binaeres DWG wird erzeugt.",
    },
    "oda_missing": {
        "it": "Per il DWG binario installa ODA File Converter (gratuito).",
        "en": "For binary DWG install ODA File Converter (free).",
        "fr": "Pour le DWG binaire installez ODA File Converter (gratuit).",
        "es": "Para DWG binario instale ODA File Converter (gratis).",
        "de": "Fuer binaeres DWG ODA File Converter installieren (kostenlos).",
    },
    # ---- CLI opzioni
    "opt_input": {
        "it": "file PDF sorgente", "en": "source PDF file",
        "fr": "fichier PDF source", "es": "archivo PDF de origen",
        "de": "quell-PDF-Datei",
    },
    "opt_output": {
        "it": "file di output (.dxf o .dwg)", "en": "output file (.dxf or .dwg)",
        "fr": "fichier de sortie (.dxf ou .dwg)", "es": "archivo de salida (.dxf o .dwg)",
        "de": "Ausgabedatei (.dxf oder .dwg)",
    },
    "opt_pages": {
        "it": "pagine da convertire: all, 1, 1,3,5-8", "en": "pages to convert: all, 1, 1,3,5-8",
        "fr": "pages a convertir : all, 1, 1,3,5-8", "es": "paginas a convertir: all, 1, 1,3,5-8",
        "de": "zu konvertierende Seiten: all, 1, 1,3,5-8",
    },
    "opt_units": {
        "it": "unita' di misura (auto = rileva il formato foglio)",
        "en": "unit of measure (auto = detect sheet format)",
        "fr": "unite de mesure (auto = detecte le format)",
        "es": "unidad de medida (auto = detecta el formato)",
        "de": "Maßeinheit (auto = erkennt Blattformat)",
    },
    "opt_no_text": {"it": "non importare il testo", "en": "do not import text",
                    "fr": "ne pas importer le texte", "es": "no importar texto",
                    "de": "Text nicht uebernehmen"},
    "opt_no_images": {"it": "non importare le immagini", "en": "do not import images",
                      "fr": "ne pas importer les images", "es": "no importar imagenes",
                      "de": "Bilder nicht uebernehmen"},
    "opt_separate": {"it": "un file DXF per pagina", "en": "one DXF file per page",
                     "fr": "un fichier DXF par page", "es": "un archivo DXF por pagina",
                     "de": "eine DXF-Datei pro Seite"},
    "opt_no_dwg": {"it": "non convertire in DWG binario (solo DXF)",
                   "en": "do not convert to binary DWG (DXF only)",
                   "fr": "ne pas convertir en DWG binaire (DXF uniquement)",
                   "es": "no convertir a DWG binario (solo DXF)",
                   "de": "nicht in binaeres DWG konvertieren (nur DXF)"},
    "opt_fills": {"it": "gestione dei riempimenti", "en": "fill handling",
                  "fr": "gestion des remplissages", "es": "gestion de rellenos",
                  "de": "Fuellungen verwalten"},
    # ---- GUI
    "gui_title": {
        "it": "PDF → DXF/DWG vettoriale", "en": "PDF → DXF/DWG vector",
        "fr": "PDF → DXF/DWG vectoriel", "es": "PDF → DXF/DWG vectorial",
        "de": "PDF → DXF/DWG Vektor",
    },
    "gui_file": {"it": "File", "en": "File", "fr": "Fichier", "es": "Archivo", "de": "Datei"},
    "gui_src": {"it": "PDF sorgente:", "en": "Source PDF:", "fr": "PDF source :",
                "es": "PDF de origen:", "de": "Quell-PDF:"},
    "gui_out": {"it": "Output:", "en": "Output:", "fr": "Sortie :", "es": "Salida:", "de": "Ausgabe:"},
    "gui_browse": {"it": "Sfoglia…", "en": "Browse…", "fr": "Parcourir…", "es": "Examinar…", "de": "Durchsuchen…"},
    "gui_opts": {"it": "Opzioni", "en": "Options", "fr": "Options", "es": "Opciones", "de": "Optionen"},
    "gui_pages": {"it": "Pagine:", "en": "Pages:", "fr": "Pages :", "es": "Paginas:", "de": "Seiten:"},
    "gui_units": {"it": "Unita:", "en": "Units:", "fr": "Unites :", "es": "Unidades:", "de": "Einheiten:"},
    "gui_text": {"it": "Testo editabile", "en": "Editable text", "fr": "Texte modifiable", "es": "Texto editable", "de": "Editierbarer Text"},
    "gui_images": {"it": "Immagini", "en": "Images", "fr": "Images", "es": "Imagenes", "de": "Bilder"},
    "gui_fills": {"it": "Riempimenti:", "en": "Fills:", "fr": "Remplissages :", "es": "Rellenos:", "de": "Fullungen:"},
    "gui_fills_solid": {"it": "solidi (HATCH)", "en": "solid (HATCH)", "fr": "solides (HATCH)", "es": "solidos (HATCH)", "de": "solide (HATCH)"},
    "gui_fills_none": {"it": "nessuno", "en": "none", "fr": "aucun", "es": "ninguno", "de": "keine"},
    "gui_separate": {"it": "Un file DXF per pagina", "en": "One DXF file per page", "fr": "Un fichier DXF par page", "es": "Un archivo DXF por pagina", "de": "Eine DXF-Datei pro Seite"},
    "gui_log": {"it": "Registro", "en": "Log", "fr": "Journal", "es": "Registro", "de": "Protokoll"},
    "gui_convert": {"it": "Converti", "en": "Convert", "fr": "Convertir", "es": "Convertir", "de": "Konvertieren"},
    "gui_ready": {"it": "Pronto.", "en": "Ready.", "fr": "Pret.", "es": "Listo.", "de": "Bereit."},
    "gui_converting": {"it": "Conversione in corso…", "en": "Converting…", "fr": "Conversion en cours…", "es": "Convirtiendo…", "de": "Konvertierung…"},
    "gui_completed": {"it": "Completato.", "en": "Completed.", "fr": "Termine.", "es": "Completado.", "de": "Abgeschlossen."},
    "gui_err": {"it": "Errore.", "en": "Error.", "fr": "Erreur.", "es": "Error.", "de": "Fehler."},
    "gui_err_sel": {"it": "Seleziona un file PDF esistente.", "en": "Select an existing PDF file.", "fr": "Selectionnez un fichier PDF existant.", "es": "Seleccione un archivo PDF existente.", "de": "Waehlen Sie eine vorhandene PDF-Datei."},
    "gui_done": {"it": "Conversione completata:", "en": "Conversion complete:", "fr": "Conversion terminee :", "es": "Conversion completada:", "de": "Konvertierung abgeschlossen:"},
    "gui_err_conv": {"it": "Errore di conversione", "en": "Conversion error", "fr": "Erreur de conversion", "es": "Error de conversion", "de": "Konvertierungsfehler"},
    "gui_choose_pdf": {"it": "Scegli il PDF", "en": "Choose the PDF", "fr": "Choisissez le PDF", "es": "Elija el PDF", "de": "Waehlen Sie das PDF"},
    "gui_save_as": {"it": "Salva come", "en": "Save as", "fr": "Enregistrer sous", "es": "Guardar como", "de": "Speichern unter"},
    "gui_converting_log": {"it": "Converto:", "en": "Converting:", "fr": "Conversion :", "es": "Convirtiendo:", "de": "Konvertiere:"},
}


def detect_lang() -> str:
    """Lingua dal sistema; fallback a DEFAULT (en)."""
    candidates = []
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var)
        if v:
            candidates.append(v)
    try:
        import locale
        loc = locale.getdefaultlocale()[0]
        if loc:
            candidates.append(loc)
    except Exception:
        pass
    try:
        import locale
        loc = locale.getlocale()[0]
        if loc:
            candidates.append(loc)
    except Exception:
        pass
    for c in candidates:
        code = c.lower().replace("_", "-").split("-")[0].split(".")[0]
        if code in SUPPORTED:
            return code
    return DEFAULT


def set_lang(lang: str | None = None) -> str:
    global _lang
    if lang:
        code = lang.lower().split("-")[0].split(".")[0]
        _lang = code if code in SUPPORTED else DEFAULT
    else:
        _lang = detect_lang()
    return _lang


def get_lang() -> str:
    return _lang


def t(key: str, **fmt) -> str:
    """Traduce la chiave nella lingua corrente (con fallback a en)."""
    entry = STRINGS.get(key)
    if not entry:
        return key
    s = entry.get(_lang) or entry.get(DEFAULT) or key
    if fmt:
        try:
            s = s.format(**fmt)
        except Exception:
            pass
    return s


# lingua iniziale rilevata dal sistema
set_lang()