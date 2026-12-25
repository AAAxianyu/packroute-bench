"""Check a returned CSV directly against worksheet facts. No reference schedules or model required."""

import csv
from collections import defaultdict
from html import escape
from io import StringIO
from pathlib import Path

from .bundle import audit, candidate, describe, expand
from .common import Fault, canonical, digest, fresh, inventory, read, require, save, write
from .judge import FIELDS, evaluate
from .materials import LOCAL

NAMES = {
    "extra": "不存在的工序",
    "format": "格式不符",
    "coverage": "工序未唯一登记",
    "unique": "重复登记",
    "machine": "设备不符",
    "capacity": "印刷色数超限",
    "process": "工艺错误",
    "duration": "工时不符",
    "release": "开工过早",
    "predecessor": "前序未完成",
    "overlap": "设备占用冲突",
}


def csv_rows(raw):
    try:
        table = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(table, [])
        require(
            len(header) == 6 and set(header) == FIELDS,
            "CSV 表头应唯一包含 order,position,process,machine,start,end，可换序",
            "materials",
        )
        rows, lines = [], []
        while True:
            line = table.line_num + 1
            fields = next(table, None)
            if fields is None:
                break
            require(len(fields) == 6, f"CSV 第 {line} 行需要六列，空行也需清理", "materials")
            require(len(rows) < 6000, "CSV 超过 6000 条记录", "materials")
            row = dict(zip(header, fields, strict=True))
            for k in ("order", "position", "start", "end"):
                val = row[k]
                if val.isascii() and val.isdigit() and len(val) <= 16:
                    row[k] = int(val)
            rows.append(row)
            lines.append(line)
        return rows, lines
    except (UnicodeError, csv.Error) as exc:
        raise Fault("请使用 UTF-8 或 UTF-8 BOM，检查 CSV 引号与列宽。", "materials") from exc


def suggestion(e):
    rule = e["rule"]
    if rule == "coverage":
        if e.get("missing_observation"):
            return f"按路线补录 {e['source']['process']}。先核对前后工序与设备空档。"
        return "同一订单位置只允许一条有效记录。先比对重行或格式错误。"
    if rule == "duration":
        finish = e["interval"][0] + e["expected"]
        return f"历时 {e['actual']}，应为 {e['expected']}，偏差 {e['delta']:+d} tick。若开工与设备无误，请核实结束时刻 {finish}。"
    if rule == "process":
        return f"对照工艺路线，核实 {e['actual']} 是否应记为 {e['expected']}。"
    if rule == "release":
        return f"开工早了 {-e['delta']} tick，不应早于 {e['expected']}。"
    if rule == "predecessor":
        return f"与前一道工序相冲 {-e['delta']} tick，请核实前序结束 {e['predecessor']['end']}。"
    if rule == "overlap":
        a, b = e["intersection"]
        return f"设备 {e['machine']} 在 [{a}, {b}) 被重复占用 {b - a} tick。比对这两条记录的机台和时间窗。"
    if rule == "machine":
        return f"核实机台 {e['actual']} 与工艺组 {', '.join(e['expected'])}，另需满足色数。"
    if rule == "capacity":
        return f"工单要求 {e['required']} 色，请核实设备色数上限与可替代机台。"
    if rule == "format":
        return (
            "核对 "
            + ", ".join(e.get("fields", []))
            + "。订单和位置为正整数，时刻为非负整数，工艺和机号为非空短文本。"
        )
    if rule == "unique":
        return "对比相同订单号和工序位置的各行，核实唯一有效的登记记录。"
    return "按工单和工艺路线核对订单号与工序位置。"


def locate(score, rows, lines):
    by_key = defaultdict(list)
    for i, row in enumerate(rows):
        by_key[row["order"], row["position"]].append(i)
    issues = []
    for e in score["evidence"]:
        k = e.get("key", [])
        indices = e.get("indices", by_key[tuple(k)])
        if not indices and "index" in e:
            indices = [e["index"]]
        if e["rule"] == "predecessor":
            indices = by_key[k[0], k[1] - 1] + indices
        ids = [lines[i] for i in indices]
        issues.append(
            dict(
                rule=e["rule"],
                title=NAMES.get(e["rule"], e["rule"]),
                key=k,
                csv_lines=ids[:32],
                more_lines=max(0, len(ids) - 32),
                advice=suggestion(e),
                evidence=e,
            )
        )
    return issues


def report(data):
    styles = (
        Path(__file__)
        .with_name("field_report.html")
        .read_text(encoding="utf-8")
        .split("<style>")[1]
        .split("</style>")[0]
    )
    score = data["score"]
    html = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">""",
        "<title>PackRoute · 交接表诊断</title><style>",
        styles,
        "</style></head><body>",
        '<header><div class="top"><div class="brand">PackRoute Bench <span>CSV 诊断 · 1.1</span></div></div></header>',
        '<div id="privacy">私有核验 · 含原表与订单信息，请勿分享。仅检查传入的 CSV，未调用模型，未改动文件。</div><main>',
        '<div class="hero"><div><div class="kicker">按六张源表逐项复算 · 基础排程</div>',
    ]
    if score["feasible"]:
        html += [
            "<h1>交接表通过业务校验</h1><p>延期 ",
            str(score["quality"]["late"]),
            " 单。请另行核实交期承诺。该表可用作同一工作区的退单模拟输入。</p>",
        ]
    else:
        html += [
            "<h1>有 ",
            str(score["violations"]),
            " 项规则未通过</h1><p>同一记录可能触发多条规则。请在副本中更正后复查，通过后才能用于模拟退单。</p>",
        ]
    html += [
        '</div><div class="stats"><div><small>CSV 数据行</small><strong>',
        str(len(data["rows"])),
        "</strong></div><div><small>预期工序</small><strong>",
        str(score["coverage"]["expected"]),
        "</strong></div></div></div>",
    ]
    if score["violations"]:
        html += ['<section><h2>按规则统计</h2><div class="switch">']
        for name, check in score["checks"].items():
            if check["violations"]:
                html += [
                    '<span class="tag bad">',
                    escape(NAMES.get(name, name)),
                    "　",
                    str(check["violations"]),
                    "</span>",
                ]
        html += [
            '</div><p class="pad faint">时间采用 tick，每分钟 1,200 tick。行号含表头，重复登记保留所有原行。明细最多显示 256 项，另有 ',
            str(score["omitted"]),
            " 项仅计入统计。</p></section>",
        ]
    for i, issue in enumerate(data["issues"], 1):
        e = issue["evidence"]
        key = issue["key"]
        pos = f"订单 {key[0]} · 第 {key[1]} 道" if key else "待核对订单或位置"
        lines = issue["csv_lines"]
        location = "CSV 第 " + ", ".join(map(str, lines)) + " 行" if lines else "CSV 缺少该行"
        if issue["more_lines"]:
            location += f" 等，另 {issue['more_lines']} 行"
        html += [
            '<section><div class="row"><h2>',
            str(i),
            ". ",
            escape(issue["title"]),
            "　",
            escape(pos),
            '</h2><span class="tag bad">',
            escape(location),
            '</span></div><p class="pad">',
            escape(issue["advice"]),
            "</p>",
        ]
        if source := e.get("source"):
            html += [
                '<p class="faint">订单 ',
                escape(source["order"]),
                "　路线 ",
                escape(source["route"]),
                "　米数 ",
                escape(source["length"]),
                "</p>",
            ]
        if cell := e.get("cell") or e.get("cells", {}).get("MinSpeed"):
            html += ['<p class="faint">设备 ', escape(cell), "</p>"]
        raw = [r for r in data["rows"] if r["line"] in lines]
        html += [
            "<details><summary>查看原记录与评分细节</summary><pre>",
            escape(canonical(raw)),
            "\n",
            escape(canonical(e)),
            "</pre></details></section>",
        ]
    html += [
        '<section><h2>独立复查</h2><p class="pad">请保留原文件，在副本中核实后指定新目录复查。下例中的工作簿和 CSV 路径请按实际情况替换。</p>',
        '<pre>packroute field diagnose "work/六表" "work/更正.csv" work/recheck</pre>',
        '<p class="faint">原件 SHA-256　',
        data["input_sha256"],
        "</p></section></main></body></html>",
    ]
    return "".join(html)


def diagnose(src, path, out, source=None):
    raw = read(path, 8 << 20)
    rows, lines = csv_rows(raw)
    a = audit(src, source)
    a["source"] = {
        **LOCAL,
        **{k: a["source"][k] for k in ("columns", "groups", "authority") if k in a["source"]},
    }
    task, _, _ = describe(a, expand(a))
    score = evaluate(task, a, candidate(task, rows))
    data = dict(
        version="local-csv/1",
        private=True,
        model=False,
        training=False,
        input_sha256=digest(raw),
        files=a["files"],
        selected=a["selected"],
        configuration=a["source"],
        task=task,
        score=score,
        rows=[dict(line=n, row=row) for n, row in zip(lines, rows, strict=True)],
        issues=locate(score, rows, lines),
    )
    page = report(data)
    root = fresh(out)
    save(root / "diagnosis.json", data)
    save(root / "candidate.json", candidate(task, rows))
    write(root / "report.html", page)
    save(root / "manifest.json", inventory(root))
    return dict(
        version=data["version"],
        feasible=score["feasible"],
        violations=score["violations"],
        omitted=score["omitted"],
        rows=len(rows),
        report="report.html",
        evidence="diagnosis.json",
        private=True,
    )
