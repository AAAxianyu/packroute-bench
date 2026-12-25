"""Compile a sealed return from a valid plan. The event and original plan stay with the evaluator."""

import csv
from io import StringIO
from pathlib import Path

from .bundle import candidate, open_task
from .common import (
    Fault,
    canonical,
    check_index,
    checksum,
    digest,
    fresh,
    integer,
    inventory,
    load,
    read,
    require,
    safe,
    same,
    save,
    write,
)
from .field_policy import validate_source
from .field_tools import Desk, public_facts
from .judge import FIELDS, evaluate
from .planning import key
from .workspace import mapping

FORMAT = "field-return/1.1"
KINDS = ("clean", "duration", "process", "missing", "mixed")
MODES = {"duration": "end", "process": "label", "missing": "insert"}
REASONS = {
    "duration": "Completion scan arrived one tick early",
    "process": "Shift export used a different process code",
    "missing": "Operation lost during table transfer",
    "clean": "Control handoff with no record loss",
}


def read_plan(path, data):
    if path is None:
        plan = data["reference"]
    elif Path(path).suffix.lower() == ".csv":
        parsed = csv.DictReader(StringIO(read(path, 8 << 20).decode("utf-8-sig"), newline=""), strict=True)
        require(
            parsed.fieldnames and len(parsed.fieldnames) == 6 and set(parsed.fieldnames) == FIELDS,
            "CSV header: order,position,process,machine,start,end",
            "materials",
        )
        rows = []
        try:
            for row in parsed:
                require(None not in row and len(rows) < 6000, "malformed or oversized CSV", "materials")
                for k in ("order", "position", "start", "end"):
                    require(
                        row[k] and row[k].isascii() and row[k].isdigit() and len(row[k]) <= 16,
                        f"invalid CSV {k} at line {parsed.line_num}",
                        "materials",
                    )
                    row[k] = int(row[k])
                rows.append(row)
        except csv.Error as exc:
            raise Fault("invalid CSV quoting", "materials") from exc
        plan = candidate(data["task"], rows)
    else:
        plan = load(path)
    result = evaluate(data["task"], data["audit"], plan)
    require(
        result["feasible"], "incoming plan invalid: " + canonical(result["evidence"][:1])[:640], "materials"
    )
    return candidate(data["task"], sorted(plan["rows"], key=key))


def generate_event(data, plan, kind, seed):
    require(kind in KINDS and integer(seed, 0, 2**32 - 1), "unknown case or invalid seed", "materials")
    p = data["problem"]
    last = {j["order"]: len(j["steps"]) for j in p["orders"]}
    movable = [r for r in plan["rows"] if r["start"] >= (p["event"] or {}).get("cut", 0)]
    kinds = {
        "clean": [],
        "duration": ["duration"],
        "process": ["process"],
        "missing": ["missing", "missing"],
        "mixed": ["missing", "duration", "process"],
    }[kind]
    edits = []
    for i, mode in enumerate(kinds):
        choices = [
            r
            for r in movable
            if (mode != "missing" or r["position"] == last[r["order"]])
            and r["order"] not in {e["order"] for e in edits}
        ]
        require(
            choices,
            f"{kind} needs {len(kinds)} distinct orders with movable operations; specify --event instead",
            "materials",
        )
        selected = min(choices, key=lambda r: digest([data["task"]["id"], seed, kind, i, *key(r)]))
        edits.append(dict(order=selected["order"], position=selected["position"], kind=mode))
    return dict(version=1, edits=edits)


def inject(plan, facts, event):
    require(
        type(event) is dict
        and set(event) == {"version", "edits"}
        and integer(event["version"], 1, 1)
        and type(event["edits"]) is list
        and len(event["edits"]) <= 4,
        "expected version 1, edits array of up to 4",
        "materials",
    )
    rows = mapping(plan["rows"])
    seen = set()
    for e in event["edits"]:
        require(
            type(e) is dict
            and set(e) == {"order", "position", "kind"}
            and integer(e["order"], 1)
            and integer(e["position"], 1)
            and type(e["kind"]) is str
            and e["kind"] in MODES,
            "edit must specify order, position and missing/duration/process",
            "materials",
        )
        k = key(e)
        require(
            k not in seen and k in rows and list(k) not in facts["frozen"],
            f"{k}: duplicate, unknown or frozen event key",
            "materials",
        )
        seen.add(k)
        if e["kind"] == "missing":
            del rows[k]
        elif e["kind"] == "duration":
            rows[k] = dict(rows[k], end=rows[k]["end"] - 1)
        else:
            rows[k] = dict(rows[k], process="P1" if rows[k]["process"] != "P1" else "P2")
    return [rows[k] for k in sorted(rows)]


def positive_actions(case, alternate=False):
    """Authorized calibration only. Construct an explicit upper bound using the validated input."""
    original = mapping(case["clean"]["rows"])
    edits = sorted(case["event"]["edits"], key=lambda e: (e["kind"] == "missing", key(e)))
    actions = [dict(tool="check")]
    for e in edits:
        r = original[key(e)]
        target = dict(order=e["order"], position=e["position"])
        a = dict(tool="edit", **target, mode=MODES[e["kind"]])
        if e["kind"] == "missing":
            a.update(machine=r["machine"], start=r["start"])
            if alternate and e == edits[-1]:
                a["start"] += 1
        actions.extend([dict(tool="inspect", **target), a, dict(tool="check")])
    return actions + [dict(tool="submit")]


def trial(case, actions):
    w = Desk(case["facts"], case["draft"], "A")
    for seq, a in enumerate(actions, 1):
        step = w.step(canonical(a), "stop", seq)
        require(step["reply"]["ok"], "calibration action rejected", "materials")
    rows = w.snapshot()["rows"]
    obj = candidate(case["data"]["task"], rows)
    return obj, evaluate(case["data"]["task"], case["data"]["audit"], obj)


def compile_case(data, plan, spec):
    validate_source(data["audit"])
    facts = public_facts(data)
    if "event" in spec:
        require(set(spec) == {"event"}, "extraneous event parameters")
        event = spec["event"]
    else:
        require(set(spec) == {"kind", "seed"}, "invalid incident spec")
        event = generate_event(data, plan, spec["kind"], spec["seed"])
    damaged = inject(plan, facts, event)
    task = data["task"]
    initial = evaluate(task, data["audit"], candidate(task, damaged))
    require(initial["feasible"] == bool(not event["edits"]), "event effect mismatch", "materials")
    identity = dict(
        version=FORMAT,
        task=task["id"],
        plan=digest(plan),
        spec=digest(spec),
        event=digest(event),
        draft=digest(damaged),
        facts=digest(facts),
        family=task["family"],
    )
    identity["id"] = digest(identity)
    case = dict(
        version=FORMAT,
        data=data,
        clean=plan,
        facts=facts,
        draft=damaged,
        event=event,
        spec=spec,
        manifest=identity,
        initial=initial,
    )
    good = positive_actions(case)
    submitted, score = trial(case, good)
    require(score["feasible"] and submitted == plan, "reference recovery failed", "materials")
    alternative, score2 = trial(case, positive_actions(case, True))
    distinct = alternative != submitted and score2["feasible"]
    if not distinct:
        # A closed record can have exactly one valid local value. Test another business schedule separately.
        alternative = next(x for x in (data["reference"], data["alternative"]) if x["rows"] != plan["rows"])
        score2 = evaluate(task, data["audit"], alternative)
    failing = [r for r in damaged] if event["edits"] else plan["rows"][:-1]
    bad = evaluate(task, data["audit"], candidate(task, failing))
    require(score2["feasible"] and not bad["feasible"], "control proof failed", "materials")
    case["calibration"] = dict(
        reference=score,
        script=good,
        alternative=alternative,
        scope="local" if distinct else "business_only",
        alternative_verdict=score2,
        negative=bad,
        negative_transformation="submit draft" if event["edits"] else "omit last row",
    )
    return case


def create(task, out, plan=None, kind="mixed", seed=17, event=None, data=None):
    task = safe(task)
    data = data or open_task(task)
    spec = {"event": load(event)} if event is not None else dict(kind=kind, seed=seed)
    candidate_plan = read_plan(plan, data)
    case = compile_case(data, candidate_plan, spec)
    root = fresh(out)
    base = fresh(root / "task")
    for name, sha in inventory(task).items():
        raw = read(task / name)
        require(digest(raw) == sha, "task changed during copy")
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        write(base / name, raw, True)
    for name in ("manifest", "clean", "draft", "initial", "calibration", "spec", "event"):
        save(root / (name + ".json"), case[name], True)
    index = dict(
        version=FORMAT,
        files=inventory(root),
        id=case["manifest"]["id"],
        imported=checksum(plan) if plan is not None else None,
    )
    save(root / "index.json", index, True)
    return case


def open_case(root, anchor=None):
    root = safe(root)
    if anchor:
        same(checksum(root / "index.json"), anchor, "case anchor")
    index = load(root / "index.json")
    require(index["version"] == FORMAT, "unknown case version")
    check_index(root, index["files"], {"index.json"})
    data = open_task(root / "task")
    spec = load(root / "spec.json")
    case = compile_case(data, read_plan(root / "clean.json", data), spec)
    for n in ("manifest", "clean", "draft", "initial", "calibration", "event"):
        same(load(root / (n + ".json")), case[n], n + ".json")
    same(index["id"], case["manifest"]["id"], "case id")
    return case


def reset_case(case, work):
    work = safe(work)
    owner = dict(version=FORMAT, owner="field", id=case["manifest"]["id"])
    if work.exists() and any(work.iterdir()):
        same(load(work / "owner.json"), owner, "unowned workspace")
        for item in work.rglob("*"):
            safe(item)
    else:
        fresh(work)
        save(work / "owner.json", owner, True)
    number = 1
    while (work / f"generation-{number:06}").exists():
        number += 1
    dest = fresh(work / f"generation-{number:06}")
    save(dest / "facts.json", case["facts"], True)
    save(dest / "draft.json", case["draft"])
    return dict(version=FORMAT, initial=case["manifest"]["draft"], generation=dest.name)
