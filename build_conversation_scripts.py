import json
import pathlib
from datetime import datetime

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = pathlib.Path("conversation_tool/save_json")
OUT = pathlib.Path("output/7月7日以降_会話スクリプト_道案内・家事.docx")
CUTOFF = "2026-07-07"
ADDITIONAL_DATES = {"2026-06-17", "2026-06-25"}
TEST_NAMES = {"あ", "ああ"}


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def keep_with_next(paragraph, value=True):
    paragraph.paragraph_format.keep_with_next = value


def voice_annotation(voice):
    if not voice:
        return []
    controls = voice.get("controls", {})
    params = voice.get("params", {})
    labels = {
        "friendly": "親しみ", "reliable": "信頼感", "calm": "落ち着き",
        "tension": "緊張", "impatience": "焦り", "sorry": "申し訳なさ",
        "energetic": "元気さ", "volume": "音量", "rate": "話速",
        "pitch": "高さ", "emphasis": "強調", "joy": "喜び",
        "anger": "怒り", "sadness": "悲しみ",
    }
    changed = []
    for key, value in controls.items():
        if value != 1.0:
            changed.append(f"{labels.get(key, key)}{value:g}")
    for key, value in params.items():
        baseline = 0.0 if key in {"joy", "anger", "sadness"} else (1.3 if key == "volume" else 1.0)
        if value != baseline:
            changed.append(f"{labels.get(key, key)}{value:g}")
    return ["声：" + "・".join(changed)] if changed else []


def event_annotation(event):
    lane = event.get("lane", "")
    value = str(event.get("value", "")).strip()
    face = event.get("face") or {}
    if lane == "face":
        if face.get("smile_overlay", {}).get("enabled"):
            return "笑顔"
        label = face.get("label") or value
        lower = label.lower()
        if "warmsmile" in lower:
            return "温かい笑顔"
        if lower.startswith("sorry"):
            return "申し訳なさそうな表情"
        if label in {"ニュートラル", "neutral"}:
            return "ニュートラルな表情"
        return label
    lane_labels = {"nod": "動作", "motion": "動作", "gesture": "動作"}
    return f"{lane_labels.get(lane, lane or '動作')}：{value}" if value else lane_labels.get(lane, lane or "動作")


def utterance_parts(u):
    if u.get("speaker") == "customer":
        text = (u.get("text") or "").strip()
        return [(text, [])] if text else []

    segments = u.get("segments", [])
    parts = []
    starts = []
    elapsed = 0.0
    for seg in segments:
        if seg.get("type") == "sentence":
            text = (seg.get("text") or "").strip()
            if text:
                starts.append((elapsed, elapsed + float(seg.get("duration", 0) or 0), len(parts)))
                parts.append([text, voice_annotation(seg.get("voice"))])
        elapsed += float(seg.get("duration", 0) or 0)

    action_only = []
    for event in u.get("events", []):
        ann = event_annotation(event)
        t = float(event.get("time", 0) or 0)
        target = None
        for start, end, idx in starts:
            if start <= t <= end:
                target = idx
                break
        if target is None and parts:
            target = min(range(len(starts)), key=lambda i: abs(starts[i][0] - t)) if starts else len(parts) - 1
        if target is None:
            action_only.append(ann)
        elif ann not in parts[target][1]:
            parts[target][1].append(ann)
    if not parts and action_only:
        return [("", action_only)]
    return [(text, anns) for text, anns in parts]


def load_records():
    records = []
    excluded = []
    for path in ROOT.glob("*/*.json"):
        if path.name not in {"direction_guidance.json", "hou_ework.json"}:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        updated = data.get("updated_at", "")
        user = str(data.get("user_name") or path.parent.name)
        if (updated < CUTOFF and updated[:10] not in ADDITIONAL_DATES) or user in TEST_NAMES:
            continue
        useful = False
        for u in data.get("utterances", []):
            if utterance_parts(u):
                useful = True
                break
        if not useful:
            excluded.append(path)
            continue
        records.append({"path": path, "data": data, "updated": updated, "user": user})
    records.sort(key=lambda r: (r["updated"][:10], r["user"], 0 if r["path"].name == "direction_guidance.json" else 1))
    return records, excluded


def setup_doc():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.72)
    section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.82)
    section.right_margin = Inches(0.82)

    normal = doc.styles["Normal"]
    normal.font.name = "Noto Sans CJK JP"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Noto Sans CJK JP")
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Noto Sans CJK JP")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Noto Sans CJK JP")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(0, 0, 0)
    normal.paragraph_format.space_after = Pt(3)
    normal.paragraph_format.line_spacing = 1.16

    for style_name, size, bold, before, after in [
        ("Title", 22, True, 0, 14), ("Heading 1", 15, True, 14, 7),
        ("Heading 2", 12, True, 9, 4), ("Heading 3", 10.5, True, 5, 2),
    ]:
        style = doc.styles[style_name]
        style.font.name = "Noto Sans CJK JP"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Noto Sans CJK JP")
        style._element.rPr.rFonts.set(qn("w:ascii"), "Noto Sans CJK JP")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Noto Sans CJK JP")
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
        if style_name == "Title":
            ppr = style._element.get_or_add_pPr()
            pbdr = ppr.find(qn("w:pBdr"))
            if pbdr is not None:
                ppr.remove(pbdr)

    if "Dialogue" not in [s.name for s in doc.styles]:
        style = doc.styles.add_style("Dialogue", WD_STYLE_TYPE.PARAGRAPH)
        style.font.name = "Noto Sans CJK JP"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Noto Sans CJK JP")
        style._element.rPr.rFonts.set(qn("w:ascii"), "Noto Sans CJK JP")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Noto Sans CJK JP")
        style.font.size = Pt(10.5)
        style.paragraph_format.left_indent = Inches(0.18)
        style.paragraph_format.first_line_indent = Inches(-0.18)
        style.paragraph_format.space_after = Pt(2.5)
        style.paragraph_format.line_spacing = 1.12
    return doc


def add_dialogue(doc, speaker, text, annotations):
    p = doc.add_paragraph(style="Dialogue")
    p.paragraph_format.keep_together = True
    lead = p.add_run(f"{speaker}：")
    lead.bold = True
    if text:
        p.add_run(text)
    if annotations:
        ann = p.add_run("（" + "、".join(annotations) + "）")
        ann.italic = True
        ann.font.color.rgb = RGBColor(70, 70, 70)


def build():
    records, excluded = load_records()
    doc = setup_doc()
    title = doc.add_paragraph("会話スクリプト", style="Title")
    title_ppr = title._p.get_or_add_pPr()
    borders = title_ppr.find(qn("w:pBdr"))
    if borders is not None:
        title_ppr.remove(borders)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph("道案内と家事", style="Subtitle")
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.runs[0].font.name = "Noto Sans CJK JP"
    sub.runs[0]._element.rPr.rFonts.set(qn("w:eastAsia"), "Noto Sans CJK JP")
    sub.runs[0].font.color.rgb = RGBColor(0, 0, 0)

    p = doc.add_paragraph()
    p.add_run("収録範囲　").bold = True
    p.add_run("2026年6月17日、6月25日、および7月7日以降に保存された「道案内」「家事」スクリプト")
    p = doc.add_paragraph()
    p.add_run("整理方法　").bold = True
    p.add_run("保存日順、識別名順。自分の発話を「自分」、ロボットの発話を「ロボ」と表記。")
    p = doc.add_paragraph()
    p.add_run("注記　").bold = True
    p.add_run("表情、動作、標準値から変更された声質は、該当するセリフの直後に括弧書きで記載。空の試用データは除外。")

    doc.add_heading("収録一覧", level=1)
    table = doc.add_table(rows=1, cols=4)
    table.autofit = False
    widths = [Inches(1.25), Inches(1.65), Inches(2.45), Inches(1.1)]
    headers = ["保存日", "識別名", "種類", "件数"]
    for i, (cell, header, width) in enumerate(zip(table.rows[0].cells, headers, widths)):
        cell.width = width
        set_cell_shading(cell, "D9EAF7")
        run = cell.paragraphs[0].add_run(header)
        run.bold = True
        run.font.color.rgb = RGBColor(0, 0, 0)
    set_repeat_table_header(table.rows[0])
    groups = {}
    for r in records:
        key = (r["updated"][:10], r["user"])
        groups.setdefault(key, []).append(r)
    for (day, user), items in groups.items():
        row = table.add_row()
        kinds = ["道案内" if x["path"].name == "direction_guidance.json" else "家事" for x in items]
        vals = [datetime.fromisoformat(day).strftime("%Y年%m月%d日"), user, "・".join(kinds), str(len(items))]
        for cell, val, width in zip(row.cells, vals, widths):
            cell.width = width
            cell.text = val
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                for run in p.runs:
                    run.font.name = "Noto Sans CJK JP"
                    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Noto Sans CJK JP")
                    run.font.size = Pt(9)

    doc.add_page_break()
    current_day = None
    current_user = None
    for idx, r in enumerate(records):
        data = r["data"]
        day = r["updated"][:10]
        if day != current_day:
            if current_day is not None:
                doc.add_page_break()
            day_label = datetime.fromisoformat(day).strftime("%Y年%m月%d日")
            doc.add_heading(day_label, level=1)
            current_day = day
            current_user = None
        if r["user"] != current_user:
            doc.add_heading(f"識別名 {r['user']}", level=2)
            current_user = r["user"]
        kind = "道案内" if r["path"].name == "direction_guidance.json" else "家事"
        h = doc.add_heading(kind, level=3)
        h.paragraph_format.keep_with_next = True
        meta = doc.add_paragraph()
        meta.paragraph_format.space_after = Pt(4)
        meta.paragraph_format.keep_with_next = True
        run = meta.add_run("保存日時 " + datetime.fromisoformat(r["updated"]).strftime("%Y年%m月%d日 %H:%M"))
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(90, 90, 90)
        for u in data.get("utterances", []):
            speaker = "自分" if u.get("speaker") == "customer" else "ロボ"
            for text, annotations in utterance_parts(u):
                add_dialogue(doc, speaker, text, annotations)

    for section in doc.sections:
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = footer.add_run("会話スクリプト")
        run.font.name = "Noto Sans CJK JP"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Noto Sans CJK JP")
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(100, 100, 100)
        footer.add_run("　")
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), "PAGE")
        footer._p.append(fld)

    doc.core_properties.title = "6月17日 6月25日 7月7日以降の会話スクリプト 道案内と家事"
    doc.core_properties.subject = "save_jsonから抽出した会話スクリプト"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(f"created={OUT} records={len(records)} users={len(set(r['user'] for r in records))} excluded_empty={len(excluded)}")


if __name__ == "__main__":
    build()
