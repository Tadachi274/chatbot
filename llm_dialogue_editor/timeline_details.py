"""Read-only timeline inspection, including short and overlapping events."""

import copy
import json
import tkinter as tk

from ..conversation_tool import ui_style as ui
from .nod_motion import nod_parameters


LANES = {"sentence": 0, "pause": 0, "voice": 1, "face": 2, "gaze": 3, "nod": 4, "head_motion": 5}
LABELS = {"sentence": "言葉", "pause": "間", "voice": "声質", "face": "表情",
          "gaze": "視線", "nod": "うなづき", "head_motion": "頭の動き"}


def timeline_items(turn):
    items = []
    start = 0.0
    for segment in turn.get("segments", []):
        duration = float(segment.get("duration_sec", 0.8))
        kind = segment["type"]
        items.append({"kind": kind, "start": start, "duration": duration, "data": copy.deepcopy(segment)})
        if kind == "sentence":
            items.append({"kind": "voice", "start": start, "duration": duration, "data": copy.deepcopy(segment)})
        start += duration
    for event in turn.get("behaviors", []):
        if event["type"] in LANES:
            items.append({"kind": event["type"], "start": float(event.get("start_sec", 0)),
                          "duration": float(event.get("duration_sec", 0.8)), "data": copy.deepcopy(event)})
    return items


def hit_items(items, x, y, scale, left=60, top=22, lane_height=30):
    found = []
    for item in items:
        start = left + item["start"] * scale
        end = start + item["duration"] * scale
        padding = max(0, (12 - (end - start)) / 2)
        row = top + LANES[item["kind"]] * lane_height
        if max(left, start - padding) <= x <= end + padding and row - 2 <= y <= row + 24:
            found.append(item)
    return found


def detail_text(item):
    data = item["data"]
    lines = [LABELS[item["kind"]], f"開始: {item['start']:.3f}秒",
             f"終了: {item['start'] + item['duration']:.3f}秒", f"長さ: {item['duration']:.3f}秒"]
    if data.get("text") is not None:
        lines += ["\n対応する言葉:", data["text"]]
    if item["kind"] == "voice":
        voice = data.get("voice") or {}
        labels = {"volume": "音量", "rate": "速度", "pitch": "高さ", "emphasis": "抑揚",
                  "joy": "喜び", "anger": "怒り", "sadness": "悲しみ"}
        lines += ["\n声質（保存値）:"] + [f"{label}: {voice.get(key, '未記録')}" for key, label in labels.items()]
    if data.get("reason"):
        lines += ["\n選択理由:", data["reason"]]
    if item["kind"] == "nod":
        try:
            lines += ["\nプリセットから解決した実行値（保存値とは別）:",
                      json.dumps(nod_parameters(data), ensure_ascii=False, indent=2)]
        except (ValueError, TypeError, KeyError) as exc:
            lines.append(f"実行値の解決エラー: {exc}")
    lines += ["\n詳細データ（保存値・表示用派生値）:", json.dumps(data, ensure_ascii=False, indent=2)]
    return "\n".join(lines)


class TimelineDetailsDialog(tk.Toplevel):
    def __init__(self, parent, items, side="現在"):
        super().__init__(parent)
        self.title(f"{side}の要素詳細")
        self.geometry(f"700x{min(680, self.winfo_screenheight() - 100)}")
        self.transient(parent)
        footer = ui.frame(self, bg="main_card")
        footer.pack(side="bottom", fill="x", padx=12, pady=10)
        ui.sub_button(footer, text="閉じる", command=self.destroy).pack(side="right")
        if len(items) > 1:
            choices = tk.Listbox(self, height=min(6, len(items)), exportselection=False)
            choices.pack(fill="x", padx=12, pady=10)
            for item in items:
                data = item["data"]
                title = data.get("text") or data.get("reason") or str(data.get("face") or data.get("strength") or "")
                choices.insert("end", f"{LABELS[item['kind']]} {item['start']:.3f}秒 / {title}")
            choices.selection_set(0)
            choices.bind("<<ListboxSelect>>", lambda event: show(choices.curselection()[0]) if choices.curselection() else None)
        area = ui.frame(self, bg="main_card")
        area.pack(fill="both", expand=True, padx=12, pady=8)
        scrollbar = tk.Scrollbar(area)
        scrollbar.pack(side="right", fill="y")
        text = tk.Text(area, wrap="word", width=1, font=ui.FONTS["body"], yscrollcommand=scrollbar.set)
        text.pack(fill="both", expand=True)
        scrollbar.configure(command=text.yview)

        def show(index):
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("1.0", detail_text(items[index]))
            text.configure(state="disabled")

        show(0)
