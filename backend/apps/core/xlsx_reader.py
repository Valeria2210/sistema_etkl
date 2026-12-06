"""Lectura de archivos .xlsx en streaming usando solo la librería estándar.

Soporta hojas con una columna por campo y también hojas donde cada fila es
una línea CSV dentro de una sola celda (como customers_master).
"""
import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _col_index(ref):
    letters = re.match(r"[A-Z]+", ref).group(0)
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return idx - 1


def _shared_strings(zf):
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    strings = []
    with zf.open("xl/sharedStrings.xml") as fh:
        for _, elem in ET.iterparse(fh, events=("end",)):
            if elem.tag == f"{NS}si":
                strings.append("".join(t.text or "" for t in elem.iter(f"{NS}t")))
                elem.clear()
    return strings


def _first_sheet_path(zf, sheet_name=None):
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map = {r.get("Id"): r.get("Target") for r in rels}
    sheets = wb.find(f"{NS}sheets")
    chosen = None
    for sh in sheets:
        if sheet_name is None or sh.get("name") == sheet_name:
            chosen = sh
            break
    if chosen is None:
        raise ValueError(f"Hoja '{sheet_name}' no encontrada")
    target = rel_map[chosen.get(f"{REL_NS}id")].lstrip("/")
    return target if target.startswith("xl/") else f"xl/{target}"


def iter_xlsx_rows(path, sheet_name=None):
    """Genera cada fila como lista de strings."""
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        sheet_path = _first_sheet_path(zf, sheet_name)
        with zf.open(sheet_path) as fh:
            for _, elem in ET.iterparse(fh, events=("end",)):
                if elem.tag != f"{NS}row":
                    continue
                cells = {}
                for c in elem.iter(f"{NS}c"):
                    ctype = c.get("t")
                    if ctype == "inlineStr":
                        value = "".join(t.text or "" for t in c.iter(f"{NS}t"))
                    else:
                        v = c.find(f"{NS}v")
                        value = v.text if v is not None else ""
                        if ctype == "s" and value:
                            value = shared[int(value)]
                    cells[_col_index(c.get("r"))] = value or ""
                elem.clear()
                if not cells:
                    continue
                row = [cells.get(i, "") for i in range(max(cells) + 1)]
                # Fila CSV embebida en una sola celda
                if len(row) == 1 and "," in row[0]:
                    row = next(csv.reader(io.StringIO(row[0])))
                yield row
