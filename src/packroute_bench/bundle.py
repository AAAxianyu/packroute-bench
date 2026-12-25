"""Task construction, calibration and read-only reconstruction from the caller's worksheets."""

from .common import check_index, digest, fresh, inventory, load, read, require, safe, same, save, write
from .judge import evaluate, oracle, ticks
from .materials import GROUPS, audit, check
from .planning import arrange, change, expand, key

RULES = dict(
    name="packaging-v1",
    format=1,
    clock="1200 tick/min; 1440 min/day; earliest InDate midnight",
    duration="roundHalfEven(1200 * (Running Meter / (MinSpeed * Ratio Speed) + SetupTime))",
    release="InDate",
    due="Deadline midnight inclusive",
    interval="[start,end)",
    tolerance=0,
    constraints=[
        "route order",
        "machine exclusivity",
        "P1 capacity",
        "start < cut immutable",
        "all other starts >= cut",
        "no interruption",
        "P2/P2b share pool",
    ],
    objective=["late orders", "total tardiness", "makespan"],
    priority="context only",
    tools=["status", "inspect", "notice", "plan", "undo", "submit"],
    tool_version=1,
    environment=["Python 3.11+", "openpyxl 3.1.5", "et-xmlfile 2.0.0", "defusedxml 0.7.1"],
)
SCENARIOS = ("base", "outage", "rush")


def candidate(task, rows):
    return dict(version=1, task_id=task["id"], rows=rows)


def facts(a, p):
    jobs = p["orders"]
    return dict(
        orders=len(jobs),
        machines=len(p["machines"]),
        operations=sum(len(j["steps"]) for j in jobs),
        p2b=sum(s["process"] == "P2b" for j in jobs for s in j["steps"]),
        m3_only=sum(
            s["process"] == "P1" and list(s["durations"]) == ["M3"] for j in jobs for s in j["steps"]
        ),
        duplicates=sum(s["status"] == "duplicate" for s in a["sheets"]),
        selected=a["selected"],
    )


def describe(a, p):
    rules = dict(RULES, groups=a["source"].get("groups", GROUPS))
    initial = dict(version=1, draft=p["old"], notice_read=False, revision=0, submitted=False)
    task = dict(
        version=1,
        family=a["source"]["family"],
        origin=a["source"]["origin"],
        scenario=p["event"]["kind"] if p["event"] else "base",
        goal="Schedule all order steps and submit the current draft. Read pending notice before revision.",
        deliverable="submission.json",
        contract=digest(rules),
        materials=digest(a),
        problem=digest(p),
        initial=digest(initial),
        event=p["event"],
        old=p["old"],
        summary=facts(a, p),
    )
    task["id"] = digest(task)
    return task, initial, rules


def mutations(task, rows):
    target = next((r for r in rows if key(r) == (13, 3) and r["process"] == "P2b"), rows[0])
    k = key(target)
    yield "missing", "coverage", [r for r in rows if key(r) != k]
    yield "duplicate", "unique", rows + [target]
    yield "extra", "extra", rows + [dict(target, order=max(r["order"] for r in rows) + 1)]
    for name, rule, data in [
        ("wrong_step", "process", {"process": "UNKNOWN"}),
        ("duration_tick", "duration", {"end": target["end"] + 1}),
        ("unknown_machine", "machine", {"machine": "?"}),
    ]:
        yield name, rule, [dict(r, **data) if key(r) == k else r for r in rows]
    if task["scenario"] == "base" and any(key(r) == (13, 1) and r["machine"] == "M3" for r in rows):
        yield (
            "printing_m1",
            "machine_or_capacity",
            [dict(r, machine="M1") if key(r) == (13, 1) else r for r in rows],
        )
    if task["event"]:
        yield "historical", task["scenario"], task["old"]


def compile_task(a, scenario):
    check(scenario in SCENARIOS, "expected base, outage or rush")
    p = expand(a)
    old = arrange(p, [], {j["order"] for j in p["orders"]})
    comparison = None
    if scenario != "base":
        parent = describe(a, p)[0]
        before = evaluate(parent, a, candidate(parent, old))
        check(before["feasible"], "old schedule failed base calibration")
        p = expand(a, change(p, old, scenario))
        p["old"] = old
    task, initial, rules = describe(a, p)
    expected, due, _ = oracle(a, p["event"])
    for j in p["orders"]:
        check(due[j["order"]] == j["due"], "deadline reconstruction mismatch")
        for s in j["steps"]:
            proc, release, colors, meters, group, _ = expected[j["order"], s["position"]]
            independent = {
                code: ticks(m, meters)
                for code, m in p["machines"].items()
                if code in group and (proc != "P1" or m["Color"] >= colors)
            }
            check(
                (proc, release, independent) == (s["process"], j["release"], s["durations"]),
                "operation mismatch",
            )
    selection = {j["order"] for j in p["orders"]}
    first = arrange(p, p["old"], selection)
    second = arrange(p, p["old"], selection, "length", "start")
    if first == second:
        second = arrange(p, p["old"], selection, "release", "finish", 1)
    refs = [candidate(task, x) for x in (first, second)]
    scores = [evaluate(task, a, x) for x in refs]
    check(first != second and all(x["feasible"] for x in scores), "reference calibration failed")
    if p["event"]:
        after = evaluate(task, a, candidate(task, old))
        check(after["checks"][scenario]["violations"], "event has no effect")
        comparison = dict(
            base_task=parent["id"],
            changed_task=task["id"],
            before=before,
            unchanged=after,
            reference_revision=scores[0],
            diagnostic_only=True,
        )
    cases = []
    for name, rule, rows in mutations(task, first):
        result = evaluate(task, a, candidate(task, rows))
        if rule == "machine_or_capacity":
            if not (result["checks"]["capacity"]["violations"] or result["checks"]["machine"]["violations"]):
                continue
            rule = "capacity" if result["checks"]["capacity"]["violations"] else "machine"
        check(
            not result["feasible"] and result["checks"][rule]["violations"],
            f"calibration {name} missed {rule}",
        )
        cases.append(
            dict(
                case=name, expected=rule, candidate_hash=result["candidate_hash"], verdict_hash=digest(result)
            )
        )
    return {
        "task": task,
        "problem": p,
        "audit": a,
        "rules": rules,
        "initial": initial,
        "reference": refs[0],
        "alternative": refs[1],
        "reference_scores": scores,
        "counterfactual": comparison,
        "calibration": cases,
    }


def build(root, out, scenario="base", source=None):
    root = safe(root)
    a = audit(root, source)
    data = compile_task(a, scenario)
    out = fresh(out)
    inputs = fresh(out / "inputs")
    save(inputs / "source.json", a["source"], True)
    for name, sha in a["files"].items():
        raw = read(root / name)
        require(digest(raw) == sha, f"{name} changed during compilation")
        write(inputs / name, raw, True)
    for name, obj in data.items():
        save(out / f"{name}.json", obj, True)
    save(out / "manifest.json", dict(version=1, id=data["task"]["id"], files=inventory(out)), True)
    return data


def open_task(root, anchor=None):
    root = safe(root)
    manifest = load(root / "manifest.json")
    if anchor:
        require(manifest["id"] == anchor, "task ID differs from caller anchor")
    check_index(root, manifest["files"], {"manifest.json"})
    data = compile_task(audit(root / "inputs"), load(root / "task.json")["scenario"])
    require(manifest["version"] == 1 and manifest["id"] == data["task"]["id"], "task ID mismatch")
    for name, obj in data.items():
        same(load(root / f"{name}.json"), obj, name + ".json")
    return data


def sample(data, out):
    out = fresh(out)
    task, a = data["task"], data["audit"]
    index = []
    for name, rule, rows in mutations(task, data["reference"]["rows"]):
        case = next((s for s in data["calibration"] if s["case"] == name), None)
        if case is None:
            continue
        obj = candidate(task, rows)
        save(out / (name + ".json"), obj)
        verdict = evaluate(task, a, obj)
        save(out / (name + ".verdict.json"), verdict)
        index.append(dict(case, origin="controlled mutation of reference", passed=verdict["passed"]))
    save(out / "index.json", index)
    return index


def reset(data, work):
    """Use new generations instead of deleting old directories, including unknown user files."""
    work = safe(work)
    mark = {"version": 1, "owner": "packroute", "task": data["task"]["id"]}
    if work.exists() and any(work.iterdir()):
        same(load(work / "owner.json"), mark, "unowned or different workspace")
        for item in work.rglob("*"):
            safe(item)
        generations = sorted(p for p in work.glob("state-*") if p.is_dir())
        require(generations, "no reset generations")
        n = int(generations[-1].name.split("-")[-1]) + 1
    else:
        fresh(work)
        save(work / "owner.json", mark, True)
        n = 1
    dest = fresh(work / f"state-{n:06}")
    save(dest / "initial.json", data["initial"], True)
    save(dest / "draft.json", data["initial"]["draft"])
    save(dest / "public.json", public_problem(data["problem"]), True)
    return dict(version=1, generation=dest.name, initial=data["task"]["initial"], task_id=mark["task"])


def public_problem(p):
    """Event details are only exposed by notice. Preserve the incoming business plan."""
    view = dict(p, event=None)
    if p["event"] and p["event"]["kind"] == "rush":
        view["orders"] = [j for j in p["orders"] if j["order"] != p["event"]["insert"]["No"]]
    return view
