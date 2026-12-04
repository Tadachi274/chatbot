import posixpath
import re
import zipfile
from functools import lru_cache
from xml.etree import ElementTree as ET

from .config import EMOTION_CATALOG_PATH


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def emotion_catalog():
    path = EMOTION_CATALOG_PATH
    return dict(_load_catalog(str(path), path.stat().st_mtime_ns))


@lru_cache(maxsize=4)
def _load_catalog(path, modified_at):
    # Names come from Excel; actuator reference values are loaded from the JSON snapshot.
    with zipfile.ZipFile(path) as archive:
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            for item in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall(f"{{{MAIN_NS}}}si"):
                strings.append("".join(item.itertext()))
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = workbook.find(f"{{{MAIN_NS}}}sheets")
        sheet = next((s for s in sheets if s.get("name") == "face_presets"), None)
        if sheet is None:
            raise ValueError("表情対応表にface_presetsシートがありません")
        relations = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        relation = next(r for r in relations.findall(f"{{{PACKAGE_NS}}}Relationship") if r.get("Id") == sheet.get(f"{{{REL_NS}}}id"))
        target = relation.get("Target")
        sheet_path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
        rows = ET.fromstring(archive.read(sheet_path)).findall(f"{{{MAIN_NS}}}sheetData/{{{MAIN_NS}}}row")

        def cell_text(cell):
            if cell.get("t") == "inlineStr":
                return "".join(t.text or "" for t in cell.iter(f"{{{MAIN_NS}}}t"))
            value = cell.find(f"{{{MAIN_NS}}}v")
            if value is None:
                return ""
            return strings[int(value.text)] if cell.get("t") == "s" else value.text or ""

        name_column = None
        catalog = {}
        for row in rows:
            for cell in row.findall(f"{{{MAIN_NS}}}c"):
                column = re.sub(r"\d+$", "", cell.get("r", ""))
                name = cell_text(cell).strip()
                if name_column is None:
                    if name == "name":
                        name_column = column
                    continue
                if column != name_column or not name or name == "name":
                    continue
                match = re.fullmatch(r"(.+?)\s*(\d+)", name)
                emotion, level = (match.group(1).strip(), int(match.group(2))) if match else (name, 1)
                if emotion == "smile":
                    continue
                if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", emotion):
                    raise ValueError(f"表情対応表の名前をコマンドにできません: {name}")
                catalog.setdefault(emotion, set()).add(level)
        if not catalog:
            raise ValueError("表情対応表から表情名を読み取れませんでした")
        return tuple((name, tuple(sorted(levels))) for name, levels in catalog.items())


def validate_emotion(emotion, level):
    levels = emotion_catalog().get(emotion)
    if levels is None:
        raise ValueError(f"表情対応表にない表情名です: {emotion}")
    try:
        number = int(level)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{emotion}のレベルは整数で指定してください: {level}") from exc
    if isinstance(level, bool) or str(level) != str(number) or number not in levels:
        raise ValueError(f"{emotion}のレベル{level}は表情対応表にありません。使用可能: {list(levels)}")
