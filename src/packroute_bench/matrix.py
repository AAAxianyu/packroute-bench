"""CPU-only reproduction, cohort exports and offline demonstration."""

from .bundle import build, reset, sample
from .common import canonical, fresh, load, read, require, safe, same, save, write
from .experiment import execute_plan, prepare
from .handoff import process
from .statistics import collect
from .trace import export_record, recorded, replay


def extras(root, tasks):
    records = []
    chain = safe(root / "extra" / "chain")
    if chain.exists():
        verified = process(chain)
        for stage in verified["stages"]:
            scene = stage["scene"]
            task_dir, path = chain / scene, chain / ("run-" + scene)
            records.append(
                (
                    f"chain-{scene}",
                    dict(
                        task=load(task_dir / "task.json"),
                        problem=load(task_dir / "problem.json"),
                        counterfactual=load(task_dir / "counterfactual.json"),
                        reference=load(task_dir / "reference.json"),
                        alternative=load(task_dir / "alternative.json"),
                        reference_scores=load(task_dir / "reference_scores.json"),
                        audit=load(chain / "base" / "audit.json"),
                    ),
                    path,
                    load(path / "verdict.json"),
                    recorded(path),
                    load(path / "header.json"),
                )
            )
    repair = safe(root / "extra" / "repair")
    if repair.exists():
        from .repair import process as check_repair

        check_repair(root, repair)
        data = tasks["tarigan-base"]
        result = load(repair / "result.json")
        records.append(
            ("repair", data, repair, result["business"], recorded(repair), load(repair / "header.json"))
        )
    stress = safe(root / "extra" / "stress")
    if stress.exists():
        data = tasks["tarigan-base"]
        anchor = load(root / "extra" / "stress-receipt.json")["seal"]
        result = replay(data, stress, anchor)
        header = load(stress / "header.json")
        require(
            header["driver"]["kind"] == "model" and header["budget"]["rounds"] == 1,
            "stress must be a one-round model trial",
        )
        records.append(("stress", data, stress, result, recorded(stress), header))
    return records


def datasets(root, summary, tasks, evidence):
    streams = {"positive": [], "failure": []}
    for row in summary["attempts"]:
        if not row["executed"]:
            continue
        name = row["slot"]
        result, events, header = evidence[name]
        group, line = export_record(tasks[row["task"]], root / "runs" / name, result, events, header)
        if line:
            streams[group].append(canonical(line) + "\n")
    return {k + ".jsonl": "".join(v) for k, v in streams.items()}


def report(root, out, quick=False, demo=False):
    from .report import render

    root = safe(root)
    summary, tasks, records = collect(root, quick)
    extra = [] if quick else extras(root, tasks)
    out = fresh(out)
    save(out / "summary.json", summary)
    save(out / "positive-index.json", summary["diversity"])
    save(out / "quick.json", [r for r in summary["attempts"] if r["quick"]])
    streams = datasets(root, summary, tasks, records)
    for filename, stream in streams.items():
        write(out / filename, stream)
    if extra and extra[-1][0] == "stress":
        _, data, path, result, events, header = extra[-1]
        bucket, record = export_record(data, path, result, events, header)
        if record and bucket == "failure":
            save(out / "stress-failure.jsonl", record)
    render(root, out / "report.html", summary, tasks, records, extra)
    if demo:
        base = build(root / "tasks" / "tarigan-base" / "inputs", out / "rebuilt")
        same(base["task"]["id"], tasks["tarigan-base"]["task"]["id"], "demo rebuild")
        reset(base, out / "work")
        reset(base, out / "work")
        sample(base, out / "controlled")
    return dict(
        version=1,
        report="report.html",
        planned=summary["totals"]["planned"],
        passed=summary["totals"]["passed"],
        groups=summary["groups"],
        exports={k: v.count("\n") for k, v in streams.items()},
    )


def verify(root, quick=False):
    root = safe(root)
    summary, tasks, records = collect(root, quick)
    derived = safe(root / "derived")
    if derived.exists() and not quick:
        same(load(derived / "summary.json"), summary, "derived/summary.json")
        same(load(derived / "positive-index.json"), summary["diversity"], "derived/positive-index.json")
        same(
            load(derived / "quick.json"), [r for r in summary["attempts"] if r["quick"]], "derived/quick.json"
        )
        for filename, stream in datasets(root, summary, tasks, records).items():
            require(
                read(derived / filename, 128 << 20) == stream.encode(), f"derived/{filename}: export drift"
            )
    extra = [] if quick else extras(root, tasks)
    return dict(
        version=1,
        verified=len(records),
        protocol=summary["protocol"],
        totals=summary["totals"],
        groups=summary["groups"],
        additional=[name for name, *_ in extra],
    )


def dispatch(x):
    if x.cmd == "chain":
        return process(x.out, x.input, x.model)
    if x.cmd == "verify-chain":
        return process(x.evidence)
    if x.cmd == "baseline":
        prepared = prepare(x.examples, x.out, x.quick)
        if not x.model:
            return prepared
        execute_plan(x.out, x.model)
        return report(x.out, x.out / "derived")
    if x.cmd == "resume":
        execute_plan(x.evidence, x.model)
        if (x.evidence / "derived").exists():
            return verify(x.evidence)
        return report(x.evidence, x.evidence / "derived")
    if x.cmd == "summarize":
        return collect(x.evidence, x.quick, strict=False)[0]
    if x.cmd == "verify":
        return verify(x.evidence, x.quick)
    if x.cmd == "report":
        return report(x.evidence, x.out, x.quick)
    if x.cmd == "demo":
        return report(x.evidence, x.out, quick=True, demo=True)
    raise ValueError("unknown command")
