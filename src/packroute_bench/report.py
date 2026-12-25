"""Build a self-contained, offline report. No browser fetches, model calls or filesystem reads at view time."""

from pathlib import Path

from .bundle import candidate, mutations
from .common import canonical, checksum, fresh, load, safe, write
from .judge import evaluate
from .trace import recorded, replay


def compact(data):
    p, task = data["problem"], data["task"]
    cf = data["counterfactual"]
    return dict(
        id=task["id"],
        epoch=p["epoch"],
        summary=task["summary"],
        family=task["family"],
        event=p["event"],
        old=p["old"],
        orders=p["orders"],
        cells=p["cells"],
        machines=p["machines"],
        author=data["audit"]["source"]["author"],
        title=data["audit"]["source"]["title"],
        changes=data["audit"]["source"]["changes"],
        files=data["audit"]["files"],
        reference=data["reference"]["rows"],
        alternative=data["alternative"]["rows"],
        scores=data["reference_scores"],
        contract=task["contract"],
        initial=task["initial"],
        counterfactual=cf,
        handoff=task.get("handoff"),
    )


def item(path, result, events, header, meta):
    submitted = result["submitted"]
    obj = load(path / ("submission.json" if submitted else "draft.json"))
    return dict(
        meta=meta,
        verdict=result,
        events=events,
        header=header,
        rows=obj["rows" if submitted else "draft"],
        seal=checksum(path / "seal.json"),
    )


def cases(data, key):
    task, a = data["task"], data["audit"]
    refs = []
    for name, rule, rows in mutations(task, data["reference"]["rows"]):
        if name not in {"missing", "printing_m1", "wrong_step", "duration_tick", "duplicate"}:
            continue
        result = evaluate(task, a, candidate(task, rows))
        if not result["passed"]:
            refs.append(dict(meta=dict(task=key, case=name), verdict=result, events=[], rows=rows))
    for i, ref in enumerate(("reference", "alternative")):
        refs.append(
            dict(
                meta=dict(task=key, case=ref),
                verdict=data["reference_scores"][i],
                events=[],
                rows=data[ref]["rows"],
            )
        )
    return refs


def standalone(path, payload):
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    if "private" in payload:
        message = (
            "私有复核 · 含订单及运行明细，仅限本地查看。请勿分享本页或导出的证据。"
            if payload["private"]
            else "本地复核 · 来源声明允许使用，分享明细前仍须复核授权。"
        )
        message += " 复算命令以 work/task、work/run 为示例，请替换为实际的任务与运行目录。"
        template = (
            template.replace("</header>", '</header><div class="wrap" role="note">' + message + "</div>")
            .replace("packroute sample TASK CASES", "packroute sample work/task work/cases")
            .replace('"packroute replay TASK RUN"', '"packroute replay work/task work/run --anchor "+r.seal')
        )
    body = canonical(payload).replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    write(path, template.replace("__PACKROUTE_DATA__", body))


def render(root, path, summary, tasks, records, extra):
    used = {r["task"] for r in summary["attempts"]}
    data = dict(
        version=1,
        summary=summary,
        tasks={k: compact(v) for k, v in tasks.items() if k in used},
        runs=[],
        cases=cases(tasks["tarigan-base"], "tarigan-base"),
        extra=[],
    )
    for row in summary["attempts"]:
        if row["executed"]:
            name = row["slot"]
            data["runs"].append(item(root / "runs" / name, *records[name], row))
    for name, task, dest, verdict, events, h in extra:
        data["tasks"][name] = compact(task)
        meta = dict(
            task=name, slot=name, scenario=h["scenario"], shop="tarigan", group=h["group"], seed=h["seed"]
        )
        if name == "repair":
            meta["repair"] = load(dest / "result.json")
            meta["damaged"] = load(dest / "damaged.json")["rows"]
        data["extra"].append(item(dest, verdict, events, h, meta))
    standalone(path, data)


def single(data, root, out):
    from .field_policy import source_policy

    root = safe(root)
    result = replay(data, root)
    h = load(root / "header.json")
    meta = dict(
        slot="local", task="local", scenario=h["scenario"], shop="local", group=h["group"], seed=h["seed"]
    )
    dossier = item(root, result, recorded(root), h, meta)
    out = fresh(out)
    standalone(
        out / "report.html",
        dict(
            version=1,
            summary=None,
            private=not source_policy(data["audit"])["eligible_source"],
            tasks=dict(local=compact(data)),
            runs=[dossier],
            cases=cases(data, "local"),
            extra=[],
        ),
    )
    return dict(version=1, report="report.html", verified=True, passed=result["passed"])
