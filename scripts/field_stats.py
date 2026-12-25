"""Recount the 1.1 field experiments from summaries and receipts with the standard library only.

Usage: python scripts/field_stats.py [PRODUCT_ROOT]

Reads field-data/derived/summary.json (first round, 60 model slots and 45 scripts),
field-data/contrast-summary.json (independent B/C study, 40 slots), the pilot summary,
every receipt, the contention scripts and the P2b example. Cross-checks each summary
attempt against its receipt and prints Markdown tables. The two studies are never added
together. Nothing is written.
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

MISSING = ("missing", "mixed")
KINDS = ("clean", "duration", "process", "missing", "mixed")
ZH = {"clean": "干净负控", "duration": "单处工时", "process": "单处工艺", "missing": "双漏行", "mixed": "混合退单"}


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def ratio(num, den):
    return f"{num} / {den}"


def cross_check(attempts, receipts_dir, label):
    receipts = {p.stem: load(p) for p in sorted(Path(receipts_dir).glob("*.json"))}
    if len(receipts) != len(attempts):
        raise SystemExit(f"{label}: {len(receipts)} receipts but {len(attempts)} summary attempts")
    for a in attempts:
        r = receipts[a["slot"]]
        for key in ("seal", "run_id", "complete", "hits", "targets", "steps", "seed", "arm"):
            if r[key] != a[key]:
                raise SystemExit(f"{label}: {a['slot']} {key} differs between summary and receipt")
        if r["driver"] != "model":
            raise SystemExit(f"{label}: {a['slot']} driver is {r['driver']}")
    return len(receipts)


def agg(items):
    c = Counter()
    for a in items:
        c["planned"] += 1
        c["complete"] += int(a["complete"])
        c["feasible"] += int(a["feasible"])
        c["submitted"] += int(a["submitted"])
        c["hits"] += a["hits"]
        c["targets"] += a["targets"]
        c["invalid"] += a["invalid"]
        c["repeat_invalid"] += a["repeat_invalid"]
        c["repeat_reads"] += a["repeat_reads"]
        c["steps"] += a["steps"]
        c["prompt_tokens"] += a["prompt_tokens"]
        c["generation_tokens"] += a["generation_tokens"]
        c["wrong_edits"] += a["wrong_edits"]
        c["wrong_values"] += a["wrong_values"]
        c["edits"] += a["edits"]
        c["budget_stop"] += int(a["budget_stop"])
        c["untouched"] += int(a["untouched"])
    return c


def rows_of(block):
    if isinstance(block, list):
        return block
    if isinstance(block, dict) and "columns" in block:
        return [dict(zip(block["columns"], row)) for row in block["rows"]]
    return []


def first_action_after_missing(run_dir):
    """Tool and mode of the action right after the first inspect that showed a missing row."""
    with open(run_dir / "events.jsonl", encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle if line.strip()]
    for i, e in enumerate(events):
        reply = e.get("reply") or {}
        result = reply.get("result") if isinstance(reply, dict) else None
        if isinstance(result, dict) and "position" in result and any(x.get("field") == "row" for x in rows_of(result.get("mismatches"))):
            if i + 1 >= len(events):
                return "预算结束"
            nxt = events[i + 1]["action"]
            return f"{nxt.get('tool')}/{nxt.get('mode')}" if isinstance(nxt, dict) else "无效动作"
    return "未看到缺行"


def first_actions(runs_dir, arms):
    counts = defaultdict(Counter)
    for d in sorted(Path(runs_dir).iterdir()):
        if d.is_dir() and any(k in d.name for k in MISSING):
            arm = d.name.split("-")[-2]
            counts[arm][first_action_after_missing(d)] += 1
    return "；".join(f"{arm} 臂 " + "，".join(f"{k} {v}" for k, v in sorted(counts[arm].items())) for arm in arms)


def table(rows, header):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(out)


def kind_arm(attempts, arms):
    rows = []
    for kind in KINDS:
        row = [ZH[kind]]
        for arm in arms:
            c = agg([a for a in attempts if a["kind"] == kind and a["arm"] == arm])
            hit = "不适用" if c["targets"] == 0 else ratio(c["hits"], c["targets"])
            row.append(f"{ratio(c['complete'], c['planned'])}，命中 {hit}，无效 {c['invalid']}")
        rows.append(row)
    return table(rows, ["问题"] + [f"{arm} 臂 完整交付" for arm in arms])


def pairs(summary, arms):
    items = summary["paired"]["items"]
    a, b = arms
    both = sum(1 for p in items if p["both"])
    neither = sum(1 for p in items if p["neither"])
    only_a = sum(1 for p in items if p[f"{a}_only"])
    only_b = sum(1 for p in items if p[f"{b}_only"])
    same_rows = sum(1 for p in items if p["same_rows"])
    same_actions = sum(1 for p in items if p["same_actions"])
    return len(items), both, neither, only_a, only_b, same_rows, same_actions


def main(root):
    root = Path(root)
    fd = root / "field-data"
    first = load(fd / "derived" / "summary.json")
    contrast = load(fd / "contrast-summary.json")
    pilot = load(fd / "contrast-pilot-summary.json")
    n1 = cross_check(first["attempts"], fd / "official" / "receipts", "first round")
    n2 = cross_check(contrast["attempts"], fd / "contrast" / "receipts", "contrast")
    n3 = cross_check(pilot["attempts"], fd / "contrast-pilot" / "receipts", "pilot")
    A = first["attempts"]
    C = contrast["attempts"]
    print(f"# 1.1 现场返修实验重新统计\n")
    print(f"首轮 {n1} 条回执、独立 B/C {n2} 条回执、C 开发小试 {n3} 条回执均与各自 summary 逐项一致。")
    print(f"首轮锁 {first['lock']}，协议 {first['protocol']}，版本 {first['version']}。")
    print(f"B/C 锁 {contrast['lock']}，协议 {contrast['protocol']}，版本 {contrast['version']}。\n")

    print("## 首轮 60 槽位（A/B，三份材料，故障种子 17，推理种子 17/41）\n")
    held_fault = [a for a in A if a["split"] == "heldout" and a["kind"] != "clean"]
    c = agg(held_fault)
    print(f"**主终点　留出含故障任务完整交付 {ratio(c['complete'], c['planned'])}**，"
          + "，".join(f"{arm} 臂 {ratio(agg([a for a in held_fault if a['arm']==arm])['complete'], agg([a for a in held_fault if a['arm']==arm])['planned'])}" for arm in "AB") + "。")
    hm = agg([a for a in held_fault if a["kind"] in MISSING])
    print(f"留出含缺行任务（双漏行、混合）完整交付 {ratio(hm['complete'], hm['planned'])}，修复命中 {ratio(hm['hits'], hm['targets'])}。")
    hs = agg([a for a in held_fault if a["kind"] not in MISSING])
    print(f"留出单处工时或工艺完整交付 {ratio(hs['complete'], hs['planned'])}，命中 {ratio(hs['hits'], hs['targets'])}。")
    hc = agg([a for a in A if a["split"] == "heldout" and a["kind"] == "clean"])
    print(f"留出干净负控完整交付 {ratio(hc['complete'], hc['planned'])}，误改 {hc['wrong_edits']}，未动其他行 {ratio(hc['untouched'], hc['planned'])}。\n")
    print(kind_arm(A, "AB") + "\n")
    rows = []
    for src, name in (("tarigan", "Tarigan，开发"), ("hold1", "松浦，留出"), ("hold2", "岚桥，留出")):
        f = agg([a for a in A if a["source"] == src and a["kind"] != "clean"])
        t = agg([a for a in A if a["source"] == src])
        rows.append([name, ratio(f["complete"], f["planned"]), ratio(t["complete"], t["planned"]), ratio(f["hits"], f["targets"]), t["invalid"]])
    f = agg(held_fault)
    t = agg([a for a in A if a["split"] == "heldout"])
    rows.append(["留出合计", ratio(f["complete"], f["planned"]), ratio(t["complete"], t["planned"]), ratio(f["hits"], f["targets"]), t["invalid"]])
    print(table(rows, ["材料", "故障交付", "含干净的交付", "修复行 / 目标", "无效调用"]) + "\n")
    tot = agg(A)
    print(f"全部 60：完整交付 {ratio(tot['complete'], tot['planned'])}，命中 {ratio(tot['hits'], tot['targets'])}，无效调用 {tot['invalid']}（其中原地重复 {tot['repeat_invalid']}），原地重读 {tot['repeat_reads']}，步数 {tot['steps']}，预算耗尽 {tot['budget_stop']}，旁改 {tot['wrong_edits']}，错值 {tot['wrong_values']}，写入 {tot['edits']} 行，完整输入 {tot['prompt_tokens']:,} token，生成 {tot['generation_tokens']:,} token。")
    n, both, neither, oa, ob, same_rows, same_actions = pairs(first, "AB")
    print(f"同任务同种子配对 {n} 对：均交付 {both}，均未交付 {neither}，仅 A {oa}，仅 B {ob}，终局排程逐行相同 {same_rows}，动作序列相同 {same_actions}。")
    print(f"含缺行 24 次中首次看到缺行后的下一步动作：{first_actions(fd / 'official' / 'runs', 'AB')}。\n")
    ctrl = first["controls"]
    rows = []
    for name, zh in (("blind", "盲交"), ("transfer", "跨问题迁移"), ("reachable", "可解性上界")):
        c = agg([x for x in ctrl if x["control"] == name])
        rows.append([zh, ratio(c["complete"], c["planned"]), ratio(c["hits"], c["targets"]), c["steps"]])
    print("脚本对照 45 份（不入模型分母）：\n\n" + table(rows, ["对照", "完整交付", "修复命中", "合计步数"]) + "\n")

    print("## 独立 B/C 40 槽位（白沙、栖禾，故障种子 29，推理种子 107/149）\n")
    prim = [a for a in C if a["kind"] in MISSING]
    pb = agg([a for a in prim if a["arm"] == "B"]); pc = agg([a for a in prim if a["arm"] == "C"])
    print(f"**预登记主终点　含缺行任务完整交付：B {ratio(pb['complete'], pb['planned'])}，C {ratio(pc['complete'], pc['planned'])}**；命中 B {ratio(pb['hits'], pb['targets'])}，C {ratio(pc['hits'], pc['targets'])}。")
    for seed in sorted({a["seed"] for a in C}):
        sb = agg([a for a in prim if a["arm"] == "B" and a["seed"] == seed]); sc = agg([a for a in prim if a["arm"] == "C" and a["seed"] == seed])
        print(f"种子 {seed}：B {ratio(sb['complete'], sb['planned'])}，C {ratio(sc['complete'], sc['planned'])}。")
    pitems = [p for p in contrast["paired"]["items"] if p["case"].split("-")[-1] in MISSING]
    print(f"含缺行 8 对配对：C 胜 {sum(1 for p in pitems if p['C_only'])}，B 胜 {sum(1 for p in pitems if p['B_only'])}，均交付 {sum(1 for p in pitems if p['both'])}，均未交付 {sum(1 for p in pitems if p['neither'])}。")
    sec = [a for a in C if a["kind"] not in MISSING and a["kind"] != "clean"]
    sb = agg([a for a in sec if a["arm"] == "B"]); sc = agg([a for a in sec if a["arm"] == "C"])
    print(f"含缺行 16 次中首次看到缺行后的下一步动作：{first_actions(fd / 'contrast' / 'runs', 'BC')}。")
    print(f"非缺行故障（工时、工艺）：B {ratio(sb['complete'], sb['planned'])}，C {ratio(sc['complete'], sc['planned'])}。")
    cl = [a for a in C if a["kind"] == "clean"]
    cb = agg([a for a in cl if a["arm"] == "B"]); cc = agg([a for a in cl if a["arm"] == "C"])
    print(f"干净负控：B {ratio(cb['complete'], cb['planned'])}，C {ratio(cc['complete'], cc['planned'])}，误改 B {cb['wrong_edits']}、C {cc['wrong_edits']}。")
    fb = agg([a for a in C if a["arm"] == "B" and a["kind"] != "clean"]); fc = agg([a for a in C if a["arm"] == "C" and a["kind"] != "clean"])
    print(f"全部故障任务：B {ratio(fb['complete'], fb['planned'])}，C {ratio(fc['complete'], fc['planned'])}。\n")
    print(kind_arm(C, "BC") + "\n")
    tb = agg([a for a in C if a["arm"] == "B"]); tc = agg([a for a in C if a["arm"] == "C"])
    rows = [[arm, ratio(t["complete"], t["planned"]), ratio(t["hits"], t["targets"]), t["invalid"], t["repeat_invalid"], t["repeat_reads"], t["steps"], f"{t['prompt_tokens']:,}", f"{t['generation_tokens']:,}", t["wrong_edits"]] for arm, t in (("B", tb), ("C", tc))]
    print(table(rows, ["臂", "完整交付", "命中", "无效调用", "重复无效", "原地重读", "总步数", "完整输入 token", "生成 token", "旁改"]) + "\n")
    n, both, neither, ob, oc, same_rows, same_actions = pairs(contrast, "BC")
    print(f"全部 {n} 对配对：均交付 {both}，均未交付 {neither}，仅 B {ob}，仅 C {oc}，终局排程逐行相同 {same_rows}，动作序列相同 {same_actions}。入训练 {contrast['totals']['eligible']} 条。")
    first_action = defaultdict(Counter)
    print(f"\nC 开发小试 {n3} 条（Tarigan，故障 29，推理 103，不入分母）：" + "；".join(f"{a['slot']} {a['steps']} 步，命中 {ratio(a['hits'], a['targets'])}，完整交付 {a['complete']}" for a in pilot["attempts"]) + "。\n")

    print("## 官方三类失败归类（导出层派生视图，不改变分母）\n")
    for label, summary in (("首轮 60", first), ("B/C 40", contrast)):
        rows = [a for a in summary["attempts"] if a["executed"]]
        env = sum(1 for a in rows if not a["complete"] and a["reason"] == "environment")
        agent = sum(1 for a in rows if not a["complete"] and a["reason"] != "environment")
        print(f"- {label}：材料缺失 0（材料错误在建任务或导出前被拒，不形成实跑记录），环境或评分故障 {env}，Agent 执行错误 {agent}，完整交付 {sum(1 for a in rows if a['complete'])}。")
    print()
    print("## 脚本示例（不入任何分母、不入训练）\n")
    for name in ("greedy", "scarce"):
        e = load(fd / "contention" / name / "external.json")
        r = e["receipt"]
        print(f"- 争用 {name}：{r['steps']} 步，命中 {ratio(r['hits'], r['targets'])}，完整交付 {r['complete']}，来源 {e['origin']}，训练 {e['training']}。")
    p = load(fd / "p2b" / "receipt.json")
    print(f"- 中间覆膜补行 P2b：{p['steps']} 步，命中 {ratio(p['hits'], p['targets'])}，完整交付 {p['complete']}，驱动 {p['driver']}。")
    comp = load(fd / "contention" / "comparison.json")
    sel = comp.get("selection", {})
    print(f"- 争用选例：{json.dumps({k: sel[k] for k in sorted(sel) if not isinstance(sel[k], (list, dict))}, ensure_ascii=False)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
