#!/usr/bin/env python3
"""Create a standalone, interactive dialogue evaluation report."""

import argparse
import json
import os
import subprocess
import sys
import webbrowser
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "reports" / "dialogue_evaluation.html"
LEGACY_OUTPUT = DEFAULT_OUTPUT.with_name("dialogue_evaluation_legacy.html")
LEGACY_PARTICIPANTS = ("user_nu", "user_yn")
METRICS = {"liking": "話し方の好み"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dialogue_lines(snapshot):
    lines = []
    for turn in snapshot.get("turns", []):
        speaker = {"user": "参加者", "robot": "ロボット"}.get(turn["speaker"], turn["speaker"])
        segments = "".join(segment.get("text") or "" for segment in turn.get("segments", []))
        speech = segments or turn.get("text")
        if speech:
            lines.append(f"{speaker}  {speech}")
    return lines


def load_report(data_dir, legacy=False):
    groups = defaultdict(list)
    warnings = []
    if legacy:
        root = data_dir / "survey_responses"
        paths = (path for person in LEGACY_PARTICIPANTS for path in (root / person).glob("*/*.json"))
    else:
        paths = (data_dir / "participants").glob("*/*/*/survey_responses/*.json")
    for path in sorted(paths):
        if legacy:
            person, scene = path.parent.parent.name, path.parent.name
            history_path = data_dir / "save_json" / person / f"{scene}_history.json"
            method = None
        else:
            scene_dir = path.parent.parent
            if (scene_dir.parent.parent.name == "default_user"
                    or scene_dir.parent.name == "ナイーブ"
                    or scene_dir.name == "morning_weather"):
                continue
            history_path = scene_dir / "history.json"
            method = scene_dir.parent.name
        try:
            response = read_json(path)
            experience = response["experience"]
            project = experience["project"]
            if (project["participant_id"] == "default_user" or project["scene_id"] == "morning_weather"
                    or project.get("method") == "naive" or response.get("method") == "naive"
                    or experience.get("researcher_preview")
                    or response.get("response_mode") == "researcher_preview"):
                continue
            if legacy and project["participant_id"] not in LEGACY_PARTICIPANTS:
                continue
            answers = {key: response["answers"][key] for key in METRICS}
            if any(type(answer["score"]) is not int or not 1 <= answer["score"] <= 7
                   for answer in answers.values()):
                raise ValueError("評価点が範囲外です")
            groups[(history_path, method)].append({
                "participant": project["participant_id"],
                "scene": project["scene_id"],
                "label": project.get("scene_label") or project["scene_id"],
                "started": experience["started_at"],
                "answered": response["answered_at"],
                "experience_id": experience["id"],
                "refs": experience["request_refs"],
                "requests": {item["history_index"]: item["request"] for item in experience["requests"]},
                "answers": answers,
                "dialogue": dialogue_lines(experience["plot_snapshot"]),
            })
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            warnings.append(f"{path.name} の回答を読み込めませんでした（{error}）")

    series = []
    for (history_path, method), records in sorted(groups.items()):
        try:
            entries = read_json(history_path)["entries"]
            if not isinstance(entries, list):
                raise ValueError("履歴の形式が不正です")
        except (OSError, ValueError, TypeError, KeyError):
            entries = []
            if any(record["refs"] for record in records):
                warnings.append(f"{history_path.relative_to(data_dir)} を読み込めませんでした。")

        # Each point represents one experience. Keep its latest submission if answered again.
        latest = {}
        for record in sorted(records, key=lambda item: item["answered"]):
            latest[record["experience_id"]] = record
        ordered = sorted(latest.values(), key=lambda item: (item["started"], item["answered"]))
        previous_refs = set()
        points = []
        for record in ordered:
            refs = record["refs"]
            changes = []
            for ref in refs:
                if ref in previous_refs:
                    continue
                request = record["requests"].get(ref)
                entry = entries[ref] if type(ref) is int and 0 <= ref < len(entries) else {}
                # The survey retains the request at the time of the experience.
                # A mismatched history entry should not be attached to that request.
                if request is None or entry.get("user_request") != request:
                    entry = {}
                judgment = entry.get("position_judgment") or {}
                changes.append({
                    "request": request,
                    "changes": entry.get("changes"),
                    "positions": (judgment.get("state") or {}).get("positions"),
                })
            points.append({
                "answers": record["answers"],
                "dialogue": record["dialogue"],
                "interval": changes,
            })
            previous_refs = set(refs)

        series.append({
            "participant": ordered[0]["participant"],
            "scene": ordered[0]["scene"],
            "label": ordered[0]["label"],
            "method": method,
            "points": points,
        })
    return {"series": series, "metrics": METRICS, "warnings": warnings}


PAGE = r"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>対話の変更と評価</title>
<style>
:root { font: 15px/1.55 system-ui, sans-serif; color: #182c39; background: #f0f5f6; }
* { box-sizing: border-box; }
body { margin: 0; }
main { max-width: 1160px; margin: auto; padding: 28px clamp(14px, 4vw, 42px); }
h1 { font-size: clamp(1.5rem, 4vw, 2.2rem); margin: 0 0 18px; }
h2 { font-size: 1.05rem; margin: 0; }
fieldset { min-width: 0; margin: 0; padding: 9px 12px 11px; border: 1px solid #c7d7db; border-radius: 8px; }
legend { font-weight: 650; padding: 0 5px; }
label { display: inline-flex; align-items: center; gap: 5px; }
input { accent-color: #146c72; margin: 0; }
button { font: inherit; color: inherit; cursor: pointer; }
:focus-visible { outline: 2px solid #146c72; outline-offset: 3px; }
.filters, .chart-card { background: #fff; border: 1px solid #c7d7db; border-radius: 14px; padding: 16px; }
.filters { display: grid; gap: 10px; margin-bottom: 14px; }
.settings { display: flex; flex-wrap: wrap; gap: 10px; }
.options { display: flex; flex-wrap: wrap; gap: 7px 17px; }
.scene-name { padding: 0 5px; border-radius: 4px; font-weight: 650; }
.participant-name { font-weight: 650; }
.chart-header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px; }
.hint { color: #4a6472; font-size: .86rem; }
.request-card { margin-top: 14px; }
.request-table { width: 100%; border-collapse: collapse; margin-top: 16px; }
.request-table caption { text-align: left; font-weight: 650; padding: 0 0 5px; }
.request-table th, .request-table td { text-align: left; vertical-align: top;
  padding: 7px 9px; border-bottom: 1px solid #dbe6e8; }
.request-table thead, .request-table tfoot { background: #f0f5f6; }
.request-table .score { text-align: center; white-space: nowrap; font-variant-numeric: tabular-nums; }
.request-table summary { cursor: pointer; color: #146c72; }
.request-table td ol, .request-table td ul { margin: 5px 0; padding-left: 20px; }
.request-table td li { overflow-wrap: anywhere; white-space: pre-wrap; }
.request-table details p { margin: 5px 0; overflow-wrap: anywhere; white-space: pre-wrap; }
.scroll { overflow-x: auto; }
#chart { position: relative; height: 480px; min-width: 380px; }
#plot { position: absolute; inset: 0; width: 100%; height: 100%; }
#legend { display: flex; flex-wrap: wrap; gap: 6px 18px; padding: 8px 0 0; }
.legend-entry { display: inline-flex; gap: 6px; align-items: center; font-size: .85rem; }
.marker { position: absolute; transform: translate(-50%, -50%); border: 0; border-radius: 5px;
          background: transparent; width: 23px; height: 23px; padding: 0; }
.marker:hover, .marker:focus-visible { background: #146c7225; }
.marker[data-count]::after { content: attr(data-count); position: absolute; top: -7px; left: 15px;
          color: #fff; background: #334d59; border-radius: 12px; padding: 0 4px; font-size: 10px; }
.callout { position: absolute; z-index: 2; width: min(320px, 48%); max-height: 192px;
           background: white; border: 1px solid #91aab1; border-left: 4px solid var(--accent);
           border-radius: 9px; box-shadow: 0 6px 24px #142c3d26; display: flex; flex-direction: column; }
.callout header { display: flex; gap: 6px; align-items: start; justify-content: space-between;
                  border-bottom: 1px solid #e2ebed; padding: 7px 10px; font-size: .82rem; }
.callout header button { border: 0; background: transparent; padding: 0 4px; }
.callout-grip { flex: 1; cursor: grab; touch-action: none; user-select: none; }
.callout-grip:active { cursor: grabbing; }
.callout-actions { display: flex; flex-shrink: 0; gap: 4px; }
.callout.is-expanded { z-index: 3; width: min(720px, calc(100% - 16px)); max-height: 375px; }
.callout.is-expanded .callout-content { font-size: 1rem; }
.callout-content { overflow: auto; padding: 7px 10px; overflow-wrap: anywhere; font-size: .86rem; }
.callout h3, .callout p, .callout li { margin: 0 0 5px; }
.callout p, .callout li { white-space: pre-wrap; }
.callout ul, .callout ol { margin: 5px 0; padding-left: 20px; }
.callout select { max-width: 100%; font: inherit; margin-bottom: 7px; }
.callout h3 { font-size: .86rem; }
#warnings:not(:empty) { margin-bottom: 12px; color: #824113; }
</style>
</head>
<body>
<main>
  <h1>対話の変更と評価</h1>
  <div id="warnings" role="status"></div>
  <section class="filters" aria-label="表示設定">
    <fieldset><legend>シーン</legend><div id="scenes" class="options"></div></fieldset>
    <fieldset><legend>参加者</legend><div id="participants" class="options"></div></fieldset>
    <div class="settings">
      <fieldset id="method-filter"><legend>手法</legend><div id="methods" class="options"></div></fieldset>
      <fieldset><legend>吹き出しに表示</legend><div id="details" class="options"></div></fieldset>
    </div>
  </section>
  <section class="chart-card" aria-labelledby="metric-title">
    <div class="chart-header">
      <h2 id="metric-title"></h2>
      <span class="hint">線分の小さな丸で要望・変更、評価点で理由・セリフを開きます。</span>
    </div>
    <div class="scroll">
      <div id="chart">
        <svg id="plot" aria-hidden="true"></svg>
        <div id="markers"></div>
        <div id="callouts"></div>
      </div>
    </div>
    <div id="legend" aria-label="凡例"></div>
  </section>
  <section class="chart-card request-card" aria-labelledby="request-title">
    <div class="chart-header">
      <h2 id="request-title">要望と話し方の好み</h2>
      <span id="request-average" class="hint" aria-live="polite"></span>
    </div>
    <div id="request-tables"></div>
  </section>
</main>
<script id="report" type="application/json">__REPORT__</script>
<script>
const report = JSON.parse(document.getElementById("report").textContent);
const byId = id => document.getElementById(id);
const participantHues = [255, 30, 153, 310, 85, 195];
const shapes = ["circle", "square", "diamond", "triangle", "cross", "hexagon"];
const sceneLightness = [34, 41.2, 48.4, 55.6, 62.8, 70];
const fixedScenes = ["fixed_scene", "busy_housework", "repeat_schedule", "return_happy", "return_tired", "staying_up"];
const sceneNames = new Map(report.series.map(series => [series.scene, series.label]));
const participants = [...new Set(report.series.map(series => series.participant))];
const participantColors = new Map(participants.map((person, index) => [
  person, participantHues[index] ?? (index * 137.508) % 360,
]));
const participantColor = (person, lightness) => `oklch(${lightness}% 0.13 ${participantColors.get(person)})`;
const preferredSceneOrder = ["return_tired", "return_happy", "busy_housework"];
const scenes = [
  ...preferredSceneOrder.filter(scene => sceneNames.has(scene)),
  ...[...sceneNames.keys()].filter(scene => !preferredSceneOrder.includes(scene)),
];
const sceneSlots = new Map(fixedScenes.map((scene, slot) => [scene, slot]).filter(([scene]) => sceneNames.has(scene)));
const vacantSlots = sceneLightness.map((_, slot) => slot).filter(slot => ![...sceneSlots.values()].includes(slot));
for (const scene of scenes.filter(scene => !sceneSlots.has(scene)).sort()) {
  sceneSlots.set(scene, vacantSlots.shift() ?? sceneSlots.size % sceneLightness.length);
}
report.series.forEach((series, index) => {
  const sceneIndex = sceneSlots.get(series.scene);
  const lightness = sceneLightness[sceneIndex];
  series.index = index;
  series.lineColor = participantColor(series.participant, lightness.toFixed(2));
  series.shape = shapes[sceneIndex % shapes.length];
});
const nameOf = series => [series.participant, series.label, series.method].filter(Boolean).join(" ／ ");
const methodDashes = {"提案手法": "none", "比較": "8 4"};
const chart = byId("chart");
const plot = byId("plot");
const opened = {interval: null, point: null};
const calloutPositions = new Map();
let expandedCallout = null;

function html(tag, parent, content) {
  const element = document.createElement(tag);
  if (content !== undefined) element.textContent = content;
  parent.append(element);
  return element;
}

function svg(tag, attributes, parent = plot) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  parent.append(element);
  return element;
}

function option(container, value, caption, checked = false, type = "checkbox", onChange = draw) {
  const label = html("label", byId(container));
  const input = html("input", label);
  Object.assign(input, {type, name: container, value, checked});
  const text = html("span", label, caption);
  input.addEventListener("change", onChange);
  return {input, text};
}

const checked = container => [...byId(container).querySelectorAll("input:checked")].map(input => input.value);

function redrawReport() {
  draw();
  drawRequestTables();
}

for (const scene of scenes) {
  const {text} = option("scenes", scene, sceneNames.get(scene), true, "checkbox", redrawReport);
  const lightness = sceneLightness[sceneSlots.get(scene)];
  text.className = "scene-name";
  text.style.color = `oklch(${lightness}% 0 0)`;
}
for (const person of participants) {
  const {text} = option("participants", person, person, true, "checkbox", redrawReport);
  text.className = "participant-name";
  text.style.color = participantColor(person, 48.4);
}
const reportMethods = new Set(report.series.map(series => series.method).filter(Boolean));
byId("method-filter").hidden = reportMethods.size === 0;
for (const method of reportMethods) {
  option("methods", method, method, true, "checkbox", redrawReport);
}
for (const [key, caption] of Object.entries({request: "要望", changes: "変更内容", position: "立場", dialogue: "セリフ", reason: "評価の理由"})) {
  option("details", key, caption, key !== "dialogue");
}
if (report.warnings.length) {
  const list = html("ul", byId("warnings"));
  report.warnings.forEach(message => html("li", list, message));
}

function pointSymbol(parent, x, y, series) {
  const group = svg("g", {transform: `translate(${x},${y})`, fill: series.lineColor,
                         stroke: "white", "stroke-width": 1.5}, parent);
  const outlines = {
    diamond: "0,-7 7,0 0,7 -7,0", triangle: "0,-7 7,6 -7,6",
    cross: "-2,-7 2,-7 2,-2 7,-2 7,2 2,2 2,7 -2,7 -2,2 -7,2 -7,-2 -2,-2",
    hexagon: "-6,-3 0,-7 6,-3 6,3 0,7 -6,3",
  };
  if (series.shape === "circle") svg("circle", {r: 6}, group);
  else if (series.shape === "square") svg("rect", {x: -5.5, y: -5.5, width: 11, height: 11}, group);
  else svg("polygon", {points: outlines[series.shape]}, group);
}

const valueText = value => typeof value === "string" ? value : JSON.stringify(value);

function changeText(change) {
  if (typeof change !== "object" || change === null) return String(change);
  const target = change.target_id ?? change.target_ids ?? change.target ?? change.path ?? change.turn_id;
  const field = change.field ?? change.parameter ?? change.element;
  const parts = [Array.isArray(target) ? target.join("、") : target, field].filter(Boolean);
  const description = change.description ?? change.change ?? change.details ?? change.detail;
  const before = change.before ?? change.before_sec ?? change.before_summary ?? change.before_duration_sec;
  const after = change.after ?? change.after_sec ?? change.after_summary ?? change.after_duration_sec;
  if (description !== undefined) parts.push(valueText(description));
  if (before !== undefined || after !== undefined) {
    parts.push(`${before === undefined ? "…" : valueText(before)} → ${after === undefined ? "…" : valueText(after)}`);
  }
  if (change.reason) parts.push(valueText(change.reason));
  return parts.join("　") || valueText(change);
}

function visibleSeries() {
  const people = checked("participants");
  const chosenScenes = checked("scenes");
  const methods = checked("methods");
  return report.series.filter(series =>
    people.includes(series.participant) && chosenScenes.includes(series.scene)
    && (!series.method || methods.includes(series.method)))
    .sort((first, second) => scenes.indexOf(first.scene) - scenes.indexOf(second.scene));
}

function requestTableDetails(cell, interval, kind) {
  if (!interval.length) {
    html("span", cell, "記録なし");
    return;
  }
  const disclosure = html("details", cell);
  html("summary", disclosure, kind === "request" ? "要望を見る" : "変更内容を見る");
  const list = html("ol", disclosure);
  for (const item of interval) {
    const row = html("li", list);
    if (kind === "request") {
      row.textContent = item.request || "記録なし";
    } else if (item.changes?.length) {
      const changes = html("ul", row);
      item.changes.forEach(change => html("li", changes, changeText(change)));
    } else {
      row.textContent = "記録なし";
    }
  }
}

function drawRequestTables() {
  const container = byId("request-tables");
  container.replaceChildren();
  const visible = visibleSeries();
  const points = visible.flatMap(series => series.points);
  const score = point => point.answers.liking.score;
  const average = items => (items.reduce((sum, item) => sum + score(item), 0) / items.length).toFixed(2);
  byId("request-average").textContent = points.length ? `表示中の全回答の平均 ${average(points)}（${points.length}件）` : "";
  if (!points.length) html("p", container, "表示するアンケート回答がありません。");
  for (const series of visible) {
    const table = html("table", container);
    table.className = "request-table";
    html("caption", table, nameOf(series));
    const headings = html("tr", html("thead", table));
    const reasonFor = point => point.answers.liking.reason?.trim();
    const showReason = series.points.some(reasonFor);
    const columns = ["体験順", "点数", "要望", "変更内容"];
    if (showReason) columns.push("理由");
    for (const heading of columns) {
      html("th", headings, heading).scope = "col";
    }
    headings.children[1].className = "score";
    const body = html("tbody", table);
    series.points.forEach((point, index) => {
      const row = html("tr", body);
      html("th", row, `第${index + 1}回`).scope = "row";
      html("td", row, score(point)).className = "score";
      requestTableDetails(html("td", row), point.interval, "request");
      requestTableDetails(html("td", row), point.interval, "changes");
      if (showReason) {
        const cell = html("td", row);
        const reason = reasonFor(point);
        if (reason) {
          const disclosure = html("details", cell);
          html("summary", disclosure, "理由を見る");
          html("p", disclosure, reason);
        }
      }
    });
    const footer = html("tr", html("tfoot", table));
    html("th", footer, "平均点").scope = "row";
    html("td", footer, average(series.points)).className = "score";
    html("td", footer, `${series.points.length}件`).colSpan = columns.length - 2;
  }
}

function intervalContent(parent, point, details) {
  html("h3", parent, "話し方の好み " + point.answers.liking.score);
  if (!["request", "changes", "position"].some(key => details.includes(key))) return;
  if (!point.interval.length) {
    html("p", parent, "この区間に追加された要望の記録はありません。");
    return;
  }
  const items = html("ol", parent);
  for (const item of point.interval) {
    const row = html("li", items);
    if (details.includes("request")) {
      html("h3", row, "要望");
      html("p", row, item.request || "記録なし");
    }
    if (details.includes("position") && item.positions) {
      const labels = {Yes: "好む", No: "好まない", Unknown: "未判明", Partner: "Partner", Tool: "Tool"};
      const axes = {human_likeness: "人間らしい要素の好み", relationship: "望む関係性"};
      html("h3", row, "立場");
      for (const [axis, label] of Object.entries(axes)) {
        const value = item.positions[axis];
        if (value) html("p", row, `${label}　${labels[value] ?? value}`);
      }
    }
    if (details.includes("changes")) {
      html("h3", row, "変更内容");
      if (item.changes?.length) {
        const list = html("ul", row);
        item.changes.forEach(change => html("li", list, changeText(change)));
      } else {
        html("p", row, "記録なし");
      }
    }
  }
}

function pointContent(parent, point, metric, details) {
  if (details.includes("reason")) {
    html("h3", parent, report.metrics[metric] + "の評価理由");
    html("p", parent, point.answers[metric].reason || "記入なし");
  }
  if (details.includes("dialogue")) {
    html("h3", parent, "セリフ");
    html("p", parent, point.dialogue.join("\n") || "記録なし");
  }
  if (!details.includes("reason") && !details.includes("dialogue")) {
    html("p", parent, "表示設定で評価の理由やセリフを選べます。");
  }
}

function callout(kind, groups, metric, details, width, height) {
  const group = groups.find(items => items.some(item => item.id === opened[kind]));
  if (!group) {
    opened[kind] = null;
    if (expandedCallout === kind) expandedCallout = null;
    return;
  }
  const anchor = group.find(item => item.id === opened[kind]);
  const {series, point, index, x, y} = anchor;
  const expanded = expandedCallout === kind;
  const box = html("section", byId("callouts"));
  box.className = expanded ? "callout is-expanded" : "callout";
  box.style.setProperty("--accent", series.lineColor);
  const header = html("header", box);
  const round = kind === "point" ? `第${index + 1}回`
    : index ? `第${index}回から第${index + 1}回` : "初回までの要望・変更";
  const grip = html("strong", header, `${nameOf(series)} · ${round}`);
  grip.className = "callout-grip";
  grip.title = "ドラッグして吹き出しを移動";
  const actions = html("div", header);
  actions.className = "callout-actions";
  const resize = html("button", actions, expanded ? "縮小" : "拡大");
  resize.dataset.resize = kind;
  resize.onclick = () => {
    expandedCallout = expanded ? null : kind;
    draw();
    byId("callouts").querySelector(`[data-resize="${kind}"]`)?.focus();
  };
  const close = html("button", actions, "×");
  close.setAttribute("aria-label", "吹き出しを閉じる");
  close.onclick = () => {
    opened[kind] = null;
    draw();
    byId("markers").querySelector(`[data-kind="${kind}"][data-anchor="${group[0].id}"]`)?.focus();
  };
  const content = html("div", box);
  content.className = "callout-content";
  content.tabIndex = 0;
  if (group.length > 1) {
    const select = html("select", content);
    select.setAttribute("aria-label", "重なっている系列を選ぶ");
    for (const item of group) {
      const choice = html("option", select, nameOf(item.series));
      choice.value = item.id;
      choice.selected = item.id === anchor.id;
    }
    select.onchange = () => {
      opened[kind] = select.value;
      draw();
      byId("callouts").querySelector(`[data-kind="${kind}"] select`)?.focus();
    };
  }
  box.dataset.kind = kind;
  if (kind === "point") pointContent(content, point, metric, details);
  else intervalContent(content, point, details);
  const initialLeft = expanded ? (width - box.offsetWidth) / 2 : kind === "interval"
    ? Math.max(4, Math.min(x - box.offsetWidth / 2, width / 2 - box.offsetWidth - 4))
    : Math.min(width - box.offsetWidth - 4, Math.max(x - box.offsetWidth / 2, width / 2 + 4));
  const initialTop = kind === "interval" ? 5 : height - box.offsetHeight - 8;
  const connector = svg("line", {x1: x, y1: y,
    stroke: series.lineColor, "stroke-width": 1.5, "stroke-dasharray": "4 3"});
  const key = kind + "-" + anchor.id;
  const clamp = (value, min, max) => Math.max(min, Math.min(value, max));
  const place = ({left, top}) => {
    left = clamp(left, 4, width - box.offsetWidth - 4);
    top = clamp(top, 4, height - box.offsetHeight - 4);
    Object.assign(box.style, {left: left + "px", top: top + "px"});
    const right = left + box.offsetWidth;
    const bottom = top + box.offsetHeight;
    const edges = [
      [left, clamp(y, top, bottom)], [right, clamp(y, top, bottom)],
      [clamp(x, left, right), top], [clamp(x, left, right), bottom],
    ];
    const [endX, endY] = edges.reduce((nearest, edge) =>
      Math.hypot(edge[0] - x, edge[1] - y) < Math.hypot(nearest[0] - x, nearest[1] - y)
        ? edge : nearest);
    connector.setAttribute("x2", endX);
    connector.setAttribute("y2", endY);
    return {left, top};
  };
  let position = place(calloutPositions.get(key) ?? {left: initialLeft, top: initialTop});
  let drag = null;
  grip.onpointerdown = event => {
    if (event.button !== 0 || drag) return;
    drag = {id: event.pointerId, x: event.clientX, y: event.clientY, ...position};
    grip.setPointerCapture(event.pointerId);
  };
  grip.onpointermove = event => {
    if (!drag || drag.id !== event.pointerId) return;
    position = place({
      left: drag.left + event.clientX - drag.x,
      top: drag.top + event.clientY - drag.y,
    });
    calloutPositions.set(key, position);
  };
  grip.onlostpointercapture = () => { drag = null; };
}

function draw() {
  [plot, byId("markers"), byId("callouts"), byId("legend")].forEach(element => element.replaceChildren());
  const metric = "liking";
  const details = checked("details");
  byId("metric-title").textContent = report.metrics[metric];
  const visible = visibleSeries();
  const width = chart.clientWidth;
  const height = chart.clientHeight;
  const rounds = Math.max(1, ...visible.map(series => series.points.length));
  const left = 42, right = width - 30, top = 38, bottom = height - 53;
  const x = round => left + (round + 0.62) * (right - left) / (rounds - 1 + 0.94);
  const y = score => bottom - (score - 1) * (bottom - top) / 6;
  const axisText = (label, x, y, anchor = "middle") => {
    svg("text", {x, y, "text-anchor": anchor, fill: "#4a6472", "font-size": 13}).textContent = label;
  };
  for (let score = 1; score <= 7; score++) {
    svg("line", {x1: left, x2: right, y1: y(score), y2: y(score), stroke: "#dbe6e8"});
    axisText(score, left - 12, y(score) + 4, "end");
  }
  for (let index = 0; index < rounds; index++) {
    const step = Math.ceil(rounds / Math.max(1, Math.floor((right - left) / 44)));
    if (index % step === 0 || index === rounds - 1) axisText(index + 1, x(index), bottom + 22);
  }
  axisText("体験順", (left + right) / 2, height - 8);
  if (!visible.length) {
    axisText("表示するシーン・参加者・手法をチェックしてください。", width / 2, height / 2);
    return;
  }

  const anchors = {interval: [], point: []};
  visible.forEach(series => {
    const positions = series.points.map((point, index) => [x(index), y(point.answers[metric].score)]);
    if (positions.length > 1) {
      svg("polyline", {points: positions.map(pair => pair.join(",")).join(" "),
        stroke: series.lineColor, "stroke-width": 2.5, "stroke-dasharray": methodDashes[series.method] ?? "none", fill: "none", "stroke-linejoin": "round"});
    }
    const legend = html("span", byId("legend"));
    legend.className = "legend-entry";
    const swatch = svg("svg", {width: 28, height: 16, "aria-hidden": "true"}, legend);
    svg("line", {x1: 0, y1: 8, x2: 28, y2: 8, stroke: series.lineColor, "stroke-width": 2.5,
      "stroke-dasharray": methodDashes[series.method] ?? "none"}, swatch);
    pointSymbol(swatch, 14, 8, series);
    html("span", legend, nameOf(series));
    series.points.forEach((point, index) => {
      const [px, py] = positions[index];
      const row = {id: `${series.index}-${index}`, series, point, index};
      anchors.point.push({...row, x: px, y: py});
      if (index || point.interval.length) {
        const [previousX, previousY] = positions[index - 1] ?? [left, py];
        anchors.interval.push({...row, x: (px + previousX) / 2, y: (py + previousY) / 2});
        if (!index) svg("line", {x1: previousX, x2: px, y1: py, y2: py, stroke: series.lineColor,
                                 "stroke-dasharray": "3 4"});
      }
    });
  });

  for (const kind of ["interval", "point"]) {
    const groups = [];
    for (const anchor of anchors[kind]) {
      const group = groups.find(([first]) => Math.hypot(first.x - anchor.x, first.y - anchor.y) < 13);
      if (group) group.push(anchor);
      else groups.push([anchor]);
      if (kind === "point") pointSymbol(plot, anchor.x, anchor.y, anchor.series);
      else svg("circle", {cx: anchor.x, cy: anchor.y, r: 4, fill: "white",
                          stroke: anchor.series.lineColor, "stroke-width": 2});
    }
    for (const group of groups) {
      const [first] = group;
      const button = html("button", byId("markers"));
      button.className = "marker";
      button.dataset.anchor = first.id;
      button.dataset.kind = kind;
      const active = group.some(item => item.id === opened[kind]);
      const caption = kind === "point" ? `第${first.index + 1}回の評価`
        : first.index ? `第${first.index + 1}回までの要望・変更` : "初回までの要望・変更";
      const label = `${caption} · ${group.map(item => nameOf(item.series)).join("、")}`;
      button.setAttribute("aria-label", label);
      button.setAttribute("aria-expanded", String(active));
      button.title = label;
      if (group.length > 1) button.dataset.count = group.length;
      Object.assign(button.style, {left: first.x + "px", top: first.y + "px"});
      button.onclick = () => {
        opened[kind] = active ? null : first.id;
        draw();
        byId("markers").querySelector(`[data-kind="${kind}"][data-anchor="${first.id}"]`)?.focus();
      };
    }
    callout(kind, groups, metric, details, width, height);
  }
}

draw();
drawRequestTables();
new ResizeObserver(draw).observe(chart);
</script>
</body>
</html>
"""


def open_report(path):
    if sys.platform == "darwin":
        # Open a local file explicitly with the default web browser.
        subprocess.run(["open", path.as_uri()], check=True)
    elif sys.platform == "win32":
        os.startfile(str(path))
    elif not webbrowser.open(path.as_uri()):
        raise OSError("既定のブラウザーを起動できませんでした")


def main():
    parser = argparse.ArgumentParser(description="対話の評価を可視化するHTMLを生成します。")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="データフォルダ")
    parser.add_argument("--output", type=Path, help="出力先")
    parser.add_argument("--legacy", action="store_true", help="user_nu と user_yn の旧アンケートを別レポートに出力")
    parser.add_argument("--no-open", action="store_true", help="HTMLの生成のみ行う")
    args = parser.parse_args()
    source = args.data_dir / ("survey_responses" if args.legacy else "participants")
    if not source.is_dir():
        parser.error(f"アンケート回答フォルダが見つかりません: {source}")
    data = load_report(args.data_dir, legacy=args.legacy)
    # Keep HTML and unusual line terminators escaped without changing survey text.
    payload = json.dumps(data, ensure_ascii=False).translate({
        ord("<"): r"\u003c",
        0x0085: r"\u0085",
        0x2028: r"\u2028",
        0x2029: r"\u2029",
    })
    output = (args.output or (LEGACY_OUTPUT if args.legacy else DEFAULT_OUTPUT)).absolute()
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as directory:
            staged = Path(directory) / output.name
            staged.write_text(PAGE.replace("__REPORT__", payload, 1), encoding="utf-8")
            staged.replace(output)
    except OSError as error:
        parser.exit(1, f"HTMLを保存できませんでした: {error}\n")
    print(f"作成しました: {output}", flush=True)
    if not args.no_open:
        try:
            open_report(output)
        except (OSError, subprocess.CalledProcessError) as error:
            parser.exit(1, f"生成したHTMLを開けませんでした: {error}\n")


if __name__ == "__main__":
    main()
