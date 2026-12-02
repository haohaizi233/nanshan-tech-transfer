#!/usr/bin/env python3
"""Extract a Tower project task list via Chrome DevTools Protocol (CDP) and export a styled Excel workbook."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import websocket
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

DEFAULT_URL_MATCH = "9cd216704b7827eef4ddba5b85fc1787/list/todos"
DEFAULT_OUTPUT = Path(__file__).resolve().parent.parent / "AI小组项目规划_任务清单.xlsx"
FONT_NAME = "微软雅黑"

EXTRACT_JS = r"""(() => {
  const projectTitle = (document.title || "").replace(/\s*-\s*Tower\s*$/i, "").trim() || "Tower项目";
  const filterBtn = document.querySelector(".todo-filter-form .active, .todo-filter-form .selected, .projects_filter_group_by .selected");
  const filterLabel = filterBtn ? filterBtn.innerText.trim() : "当前视图";
  const totalBadge = document.querySelector(".group-summary-row, [class*='summary']");
  const rows = Array.from(document.querySelectorAll("tr-grid-todo-row"));

  const cleanPlaceholder = (txt) => {
    const t = (txt || "").trim();
    return (t === "添加" || t === "未指派") ? "" : t;
  };

  const items = rows.map((row) => {
    let depth = 0;
    let p = row.parentElement;
    while (p) {
      if (p.classList && p.classList.contains("grid-subtodo-group")) depth += 1;
      p = p.parentElement;
    }

    const titleShadow = row.querySelector("tr-grid-todo-title-cell .todo-content-input--shadow");
    const titleRest = row.querySelector("tr-grid-todo-title-cell .todo-rest");
    const title = (titleShadow ? titleShadow.innerText : (titleRest ? titleRest.innerText : "")).trim();

    const subCountEl = row.querySelector("tr-grid-todo-title-cell .count");
    const subProgress = subCountEl ? subCountEl.innerText.trim() : "";

    const priorityCell = row.querySelector(":scope > .row-content [key='priority']");
    const priority = priorityCell ? priorityCell.innerText.trim() : "";
    const priorityKey = priorityCell ? (priorityCell.getAttribute("value") || "") : "";

    const dueCell = row.querySelector(":scope > .row-content [key='due_date']");
    const dueValue = dueCell ? (dueCell.getAttribute("value") || "") : "";
    const dueText = dueCell ? dueCell.innerText.trim() : "";

    const assigneeCell = row.querySelector(":scope > .row-content [key='assignee_guid']");
    const assignee = cleanPlaceholder(assigneeCell ? assigneeCell.innerText : "");

    const problemCell = row.querySelector(":scope > .row-content [key='string_2ZaehxGa']");
    const problem = cleanPlaceholder(problemCell ? problemCell.innerText : "");

    const scoreCell = row.querySelector(":scope > .row-content [key='number_qR29imD1']");
    const score = cleanPlaceholder(scoreCell ? scoreCell.innerText : "");

    const detailAttr = row.getAttribute("detail-url") || "";
    const detailUrl = detailAttr.startsWith("http")
      ? detailAttr
      : (detailAttr ? `https://tower.im${detailAttr}` : "");

    return {
      guid: row.getAttribute("guid") || "",
      depth,
      title,
      subProgress,
      priority,
      priorityKey,
      dueValue,
      dueText,
      assignee,
      problem,
      score,
      detailUrl,
    };
  });

  return JSON.stringify({
    projectTitle,
    filterLabel,
    url: location.href,
    rowCount: items.length,
    summaryText: totalBadge ? totalBadge.innerText.replace(/\s+/g, " ").trim() : "",
    items,
  });
})()"""


def _cdp_call(
    ws: websocket.WebSocket,
    method: str,
    params: dict[str, Any] | None = None,
    session_id: str | None = None,
    req_counter: list[int] | None = None,
) -> dict[str, Any]:
    if req_counter is None:
        req_counter = [0]
    req_counter[0] += 1
    cid = req_counter[0]
    msg: dict[str, Any] = {"id": cid, "method": method, "params": params or {}}
    if session_id:
        msg["sessionId"] = session_id
    ws.send(json.dumps(msg))
    while True:
        resp = json.loads(ws.recv())
        if resp.get("id") == cid:
            if "error" in resp:
                raise RuntimeError(f"CDP {method} failed: {resp['error']}")
            return resp


def fetch_tower_data(url_match: str) -> dict[str, Any]:
    port_file = Path.home() / "AppData/Local/Google/Chrome/User Data/DevToolsActivePort"
    if not port_file.exists():
        raise FileNotFoundError(f"Chrome DevToolsActivePort not found at {port_file}")

    lines = [
        line.strip()
        for line in port_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(lines) < 2:
        raise RuntimeError(f"Unexpected DevToolsActivePort content: {lines}")

    port, ws_path = lines[0], lines[1]
    ws = websocket.create_connection(f"ws://127.0.0.1:{port}{ws_path}", timeout=15)
    counter = [0]
    try:
        targets = _cdp_call(ws, "Target.getTargets", req_counter=counter)["result"][
            "targetInfos"
        ]
        page = next(
            (
                t
                for t in targets
                if t.get("type") == "page" and url_match in t.get("url", "")
            ),
            None,
        )
        if not page:
            raise RuntimeError(f"No open Chrome page matching '{url_match}' was found.")

        sid = _cdp_call(
            ws,
            "Target.attachToTarget",
            {"targetId": page["targetId"], "flatten": True},
            req_counter=counter,
        )["result"]["sessionId"]

        eval_res = _cdp_call(
            ws,
            "Runtime.evaluate",
            {"expression": EXTRACT_JS, "returnByValue": True},
            session_id=sid,
            req_counter=counter,
        )
        raw_val = eval_res.get("result", {}).get("result", {}).get("value")
        if not raw_val:
            raise RuntimeError(f"Empty evaluation result from Tower page: {eval_res}")
        return json.loads(raw_val)
    finally:
        ws.close()


def _parse_due_date(due_value: str, due_text: str, today: dt.date) -> tuple[str, str]:
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", due_value or "")
    if not dates:
        if due_text:
            return due_text, "未设置"
        return "", "未设置"

    start_str = dates[0]
    end_str = dates[-1]
    display = start_str if start_str == end_str else f"{start_str} ~ {end_str}"

    end_date = dt.date.fromisoformat(end_str)
    delta = (end_date - today).days
    if delta < 0:
        status = f"已逾期 ({-delta}天)"
    elif delta == 0:
        status = "今日到期"
    elif delta <= 7:
        status = f"近期到期 ({delta}天内)"
    else:
        status = "正常"
    return display, status


def _level_label(depth: int) -> str:
    if depth == 0:
        return "一级项目"
    if depth == 1:
        return "二级任务"
    if depth == 2:
        return "三级子任务"
    return f"{depth + 1}级子任务"


def enrich_rows(
    raw_items: list[dict[str, Any]], today: dt.date
) -> list[dict[str, Any]]:
    counts: list[int] = []
    current_project = ""
    enriched: list[dict[str, Any]] = []

    for item in raw_items:
        depth = int(item.get("depth", 0))
        while len(counts) <= depth:
            counts.append(0)
        counts[depth] += 1
        counts = counts[: depth + 1]
        seq = ".".join(str(c) for c in counts)

        title = item.get("title", "").strip()
        if depth == 0:
            current_project = title

        due_display, time_status = _parse_due_date(
            item.get("dueValue", ""), item.get("dueText", ""), today
        )

        score_raw = item.get("score", "").strip()
        score_val: Any = score_raw
        if score_raw:
            try:
                num = float(score_raw)
                score_val = int(num) if num.is_integer() else num
            except ValueError:
                pass

        enriched.append(
            {
                "seq": seq,
                "depth": depth,
                "level": _level_label(depth),
                "project": current_project,
                "title": title,
                "sub_progress": item.get("subProgress", "").strip(),
                "priority": item.get("priority", "").strip() or "普通",
                "due_date": due_display,
                "time_status": time_status,
                "assignee": item.get("assignee", "").strip(),
                "problem": item.get("problem", "").strip(),
                "score": score_val,
                "detail_url": item.get("detailUrl", "").strip(),
            }
        )
    return enriched


def _thin_border(color: str = "CBD5E1") -> Border:
    side = Side(style="thin", color=color)
    return Border(left=side, right=side, top=side, bottom=side)


def _apply_priority_style(cell: Any, priority: str) -> None:
    styles = {
        "最高": ("FDE8E8", "C53030", True),
        "较高": ("FEF3C7", "B45309", True),
        "普通": ("F1F5F9", "475569", False),
        "较低": ("ECFDF5", "047857", False),
    }
    bg, fg, bold = styles.get(priority, ("F1F5F9", "475569", False))
    cell.fill = PatternFill("solid", fgColor=bg)
    cell.font = Font(name=FONT_NAME, size=9.5, bold=bold, color=fg)
    cell.alignment = Alignment(horizontal="center", vertical="center")


def _apply_status_style(cell: Any, status: str) -> None:
    if status.startswith("已逾期"):
        bg, fg, bold = "FFF1F2", "BE123C", True
    elif status == "今日到期":
        bg, fg, bold = "FFEDD5", "C2410C", True
    elif status.startswith("近期到期"):
        bg, fg, bold = "FEF9C3", "854D0E", True
    elif status == "正常":
        bg, fg, bold = "ECFDF5", "065F46", False
    else:
        cell.font = Font(name=FONT_NAME, size=9.5, color="94A3B8")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        return

    cell.fill = PatternFill("solid", fgColor=bg)
    cell.font = Font(name=FONT_NAME, size=9.5, bold=bold, color=fg)
    cell.alignment = Alignment(horizontal="center", vertical="center")


def build_detail_sheet(
    wb: Workbook,
    project_title: str,
    filter_label: str,
    rows: list[dict[str, Any]],
    exported_at: dt.datetime,
) -> None:
    ws = wb.active
    ws.title = "任务明细"
    ws.views.sheetView[0].showGridLines = True

    top_count = sum(1 for r in rows if r["depth"] == 0)

    # Row 1: Title banner
    ws.merge_cells("A1:L1")
    ws["A1"] = f"{project_title} — 任务清单"
    ws["A1"].fill = PatternFill("solid", fgColor="1F4E78")
    ws["A1"].font = Font(name=FONT_NAME, size=15, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 34

    # Row 2: Metadata bar
    ws.merge_cells("A2:L2")
    ws["A2"] = (
        f"来源：Tower  |  视图：{filter_label}  |  导出时间：{exported_at.strftime('%Y-%m-%d %H:%M')}"
        f"  |  任务总数：{len(rows)} 条（一级项目 {top_count} 个）"
    )
    ws["A2"].fill = PatternFill("solid", fgColor="EDF2F7")
    ws["A2"].font = Font(name=FONT_NAME, size=9.5, color="4A5568")
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 22

    headers = [
        "序号",
        "层级",
        "所属项目",
        "任务标题",
        "子任务进度",
        "优先级",
        "截止日期",
        "时间状态",
        "负责人",
        "遇到的问题",
        "积分",
        "Tower链接",
    ]
    header_fill = PatternFill("solid", fgColor="2B5B84")
    header_font = Font(name=FONT_NAME, size=10.5, bold=True, color="FFFFFF")
    header_align = Alignment(horizontal="center", vertical="center")
    border = _thin_border("CBD5E1")
    top_project_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="medium", color="90B4CE"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    ws.row_dimensions[3].height = 28
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col_idx, value=text)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align
        cell.border = border

    for idx, row in enumerate(rows, start=4):
        depth = row["depth"]
        if depth == 0:
            display_title = row["title"]
            row_fill = PatternFill("solid", fgColor="E8F1FA")
            row_font = Font(name=FONT_NAME, size=10.5, bold=True, color="1A202C")
            base_height = 26
            row_border = top_project_border
            title_align = Alignment(
                horizontal="left", vertical="center", wrap_text=True
            )
        elif depth == 1:
            display_title = f"├─ {row['title']}"
            row_fill = PatternFill("solid", fgColor="FFFFFF")
            row_font = Font(name=FONT_NAME, size=10, bold=False, color="1E293B")
            base_height = 23
            row_border = border
            title_align = Alignment(
                horizontal="left", vertical="center", indent=1, wrap_text=True
            )
        else:
            display_title = f"└─ {row['title']}"
            row_fill = PatternFill("solid", fgColor="FAFAFC")
            row_font = Font(name=FONT_NAME, size=9.5, bold=False, color="334155")
            base_height = 22
            row_border = border
            title_align = Alignment(
                horizontal="left",
                vertical="center",
                indent=min(depth, 5),
                wrap_text=True,
            )

        values = [
            row["seq"],
            row["level"],
            row["project"],
            display_title,
            row["sub_progress"],
            row["priority"],
            row["due_date"],
            row["time_status"],
            row["assignee"],
            row["problem"],
            row["score"],
            "打开" if row["detail_url"] else "",
        ]

        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=idx, column=col_idx, value=val)
            cell.fill = row_fill
            cell.font = row_font
            cell.border = row_border
            if col_idx in (1, 2, 5, 7, 9, 11):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in (3, 10):
                cell.alignment = Alignment(
                    horizontal="left", vertical="center", wrap_text=(col_idx == 10)
                )

        ws.cell(row=idx, column=4).alignment = title_align
        _apply_priority_style(ws.cell(row=idx, column=6), row["priority"])
        _apply_status_style(ws.cell(row=idx, column=8), row["time_status"])

        link_cell = ws.cell(row=idx, column=12)
        if row["detail_url"]:
            link_cell.hyperlink = row["detail_url"]
            link_cell.font = Font(
                name=FONT_NAME, size=9.5, color="2563EB", underline="single"
            )
        link_cell.alignment = Alignment(horizontal="center", vertical="center")

        # Dynamic row height for wrapped titles/problems
        title_lines = max(1, math.ceil((len(display_title) + depth * 2) / 30))
        prob_lines = (
            max(1, math.ceil(len(row["problem"]) / 18)) if row["problem"] else 1
        )
        needed_height = max(base_height, max(title_lines, prob_lines) * 18 + 6)
        ws.row_dimensions[idx].height = needed_height
        ws.row_dimensions[idx].outlineLevel = min(depth, 7)

    last_row = 3 + len(rows)
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:L{last_row}"

    widths = {
        1: 9,
        2: 11,
        3: 20,
        4: 48,
        5: 12,
        6: 10,
        7: 14,
        8: 16,
        9: 12,
        10: 26,
        11: 9,
        12: 10,
    }
    for col_idx, w in widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def _write_summary_table(
    ws: Any,
    start_row: int,
    section_title: str,
    headers: list[str],
    data_rows: list[list[Any]],
    percent_cols: set[int] | None = None,
) -> int:
    percent_cols = percent_cols or set()
    border = _thin_border("CBD5E1")
    col_count = len(headers)

    ws.merge_cells(
        start_row=start_row, start_column=1, end_row=start_row, end_column=col_count
    )
    sec_cell = ws.cell(row=start_row, column=1, value=section_title)
    sec_cell.font = Font(name=FONT_NAME, size=11, bold=True, color="1F4E78")
    sec_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[start_row].height = 24

    hdr_row = start_row + 1
    ws.row_dimensions[hdr_row].height = 24
    hdr_fill = PatternFill("solid", fgColor="2B5B84")
    hdr_font = Font(name=FONT_NAME, size=10, bold=True, color="FFFFFF")
    for c_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=hdr_row, column=c_idx, value=h)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border

    cur_row = hdr_row + 1
    for r_i, values in enumerate(data_rows):
        ws.row_dimensions[cur_row].height = 22
        zebra = PatternFill("solid", fgColor="F8FAFC" if r_i % 2 == 1 else "FFFFFF")
        for c_idx, val in enumerate(values, start=1):
            c = ws.cell(row=cur_row, column=c_idx, value=val)
            c.fill = zebra
            c.font = Font(name=FONT_NAME, size=10, color="1E293B")
            c.border = border
            if c_idx in percent_cols:
                c.number_format = "0.0%"
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx == 1:
                c.alignment = Alignment(horizontal="left", vertical="center")
            else:
                c.alignment = Alignment(horizontal="center", vertical="center")
        cur_row += 1

    return cur_row + 1


def build_summary_sheet(
    wb: Workbook,
    project_title: str,
    rows: list[dict[str, Any]],
) -> None:
    ws = wb.create_sheet(title="汇总统计")
    ws.views.sheetView[0].showGridLines = True

    ws.merge_cells("A1:G1")
    ws["A1"] = f"{project_title} — 统计汇总"
    ws["A1"].fill = PatternFill("solid", fgColor="1F4E78")
    ws["A1"].font = Font(name=FONT_NAME, size=15, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 34

    total = len(rows)
    top_projects = [r for r in rows if r["depth"] == 0]
    sub_tasks = [r for r in rows if r["depth"] > 0]
    overdue_all = sum(1 for r in rows if r["time_status"].startswith("已逾期"))
    unassigned = sum(1 for r in rows if not r["assignee"])
    highest_cnt = sum(1 for r in rows if r["priority"] == "最高")
    high_cnt = sum(1 for r in rows if r["priority"] == "较高")

    next_row = 3
    next_row = _write_summary_table(
        ws,
        next_row,
        "一、总体概览",
        ["指标名称", "数值", "说明"],
        [
            ["任务总数", total, "包含所有一级项目及展开的子任务"],
            ["一级项目数", len(top_projects), "顶层项目/模块数量"],
            ["二/三级子任务数", len(sub_tasks), "各项目下的拆分子任务数量"],
            ["最高优先级任务", highest_cnt, "优先级标记为“最高”的任务"],
            ["较高优先级任务", high_cnt, "优先级标记为“较高”的任务"],
            ["已逾期任务数", overdue_all, "截止日期早于导出当日的任务"],
            ["未指派负责人任务", unassigned, "未填写负责人的任务"],
        ],
    )

    # By Top-level Project
    proj_rows: list[list[Any]] = []
    for p in top_projects:
        pname = p["title"]
        children = [r for r in rows if r["project"] == pname and r["depth"] > 0]
        overdue_sub = sum(1 for r in children if r["time_status"].startswith("已逾期"))
        proj_rows.append(
            [
                pname,
                p["assignee"] or "未指派",
                p["priority"],
                p["due_date"] or "未设置",
                p["time_status"],
                len(children),
                overdue_sub,
            ]
        )
    next_row = _write_summary_table(
        ws,
        next_row,
        "二、按一级项目汇总",
        [
            "项目名称",
            "负责人",
            "优先级",
            "截止日期",
            "时间状态",
            "下属任务数",
            "已逾期子任务数",
        ],
        proj_rows,
    )

    # By Assignee
    assignee_counter = Counter(r["assignee"] or "未指派" for r in rows)
    assignee_rows: list[list[Any]] = []
    for name, cnt in sorted(assignee_counter.items(), key=lambda x: (-x[1], x[0])):
        subset = [r for r in rows if (r["assignee"] or "未指派") == name]
        p_highest = sum(1 for r in subset if r["priority"] == "最高")
        p_high = sum(1 for r in subset if r["priority"] == "较高")
        p_overdue = sum(1 for r in subset if r["time_status"].startswith("已逾期"))
        assignee_rows.append(
            [name, cnt, (cnt / total) if total else 0, p_highest, p_high, p_overdue]
        )

    next_row = _write_summary_table(
        ws,
        next_row,
        "三、按负责人汇总",
        ["负责人", "负责任务数", "占比", "最高优先级", "较高优先级", "已逾期数"],
        assignee_rows,
        percent_cols={3},
    )

    # By Priority
    prio_order = ["最高", "较高", "普通", "较低"]
    prio_counter = Counter(r["priority"] for r in rows)
    prio_rows: list[list[Any]] = []
    for p in prio_order:
        if prio_counter.get(p, 0) > 0:
            cnt = prio_counter[p]
            prio_rows.append([p, cnt, (cnt / total) if total else 0])
    for p, cnt in prio_counter.items():
        if p not in prio_order:
            prio_rows.append([p, cnt, (cnt / total) if total else 0])

    _write_summary_table(
        ws,
        next_row,
        "四、按优先级汇总",
        ["优先级", "任务数", "占比"],
        prio_rows,
        percent_cols={3},
    )

    col_widths = {1: 28, 2: 14, 3: 14, 4: 16, 5: 18, 6: 14, 7: 16}
    for c_idx, w in col_widths.items():
        ws.column_dimensions[get_column_letter(c_idx)].width = w

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export Tower todo list via Chrome CDP to styled Excel."
    )
    parser.add_argument(
        "--url-match",
        default=DEFAULT_URL_MATCH,
        help="Substring to match Tower tab URL.",
    )
    parser.add_argument(
        "--output", default=str(DEFAULT_OUTPUT), help="Output .xlsx file path."
    )
    args = parser.parse_args()

    now = dt.datetime.now()
    raw = fetch_tower_data(args.url_match)
    rows = enrich_rows(raw["items"], now.date())

    wb = Workbook()
    build_detail_sheet(wb, raw["projectTitle"], raw["filterLabel"], rows, now)
    build_summary_sheet(wb, raw["projectTitle"], rows)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    print(f"Exported {len(rows)} tasks from '{raw['projectTitle']}' to: {out_path}")


if __name__ == "__main__":
    main()
