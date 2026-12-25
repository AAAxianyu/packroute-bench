"""Reconstruct all denominators, evidence links and quality vectors from independently replayed attempts."""

from collections import Counter, defaultdict

from .common import checksum, digest, integer, load, require, safe, same
from .experiment import read_tasks
from .trace import recorded, replay

METRICS = ("late", "tardiness", "makespan")


def totals(rows):
    done = [r for r in rows if r["executed"]]
    complete = [r for r in done if r["passed"]]
    q = [r["quality"] for r in complete]
    buckets = Counter(r["level"] for r in done)
    reasons = Counter(r["cause"] for r in rows if not r["passed"])
    return dict(
        planned=len(rows),
        actual=len(done),
        scored=len(done) - buckets["unassessable"],
        passed=len(complete),
        partial=buckets["partial"],
        failed=buckets["failed"],
        unassessable=buckets["unassessable"],
        not_run=len(rows) - len(done),
        tasks=len({r["task"] for r in rows}),
        first_pass=len({r["task"] for r in complete if r["attempt"] == 1}),
        any_pass=len({r["task"] for r in complete}),
        failures=dict(reasons),
        quality_means={k: round(sum(val[k] for val in q) / len(q), 3) if q else None for k in METRICS},
        **{
            k: sum(r[k] for r in done)
            for k in (
                "steps",
                "errors",
                "prompt_tokens",
                "suffix_tokens",
                "generation_tokens",
                "replay_us",
                "duration_ms",
            )
        },
    )


def group_by(rows, *fields):
    buckets = defaultdict(list)
    for row in rows:
        buckets["/".join(row[k] for k in fields)].append(row)
    return {k: totals(v) for k, v in sorted(buckets.items())}


def verify_attempt(root, cell, data):
    name = cell["slot"]
    path = root / "runs" / name
    receipt = load(root / "receipts" / (name + ".json"))
    same(receipt["cell"], cell, f"{name} receipt.cell")
    same(receipt["version"], 1, "receipt version")
    require(integer(receipt["replay_us"]), f"{name} replay time")
    h = load(path / "header.json")
    for field in ("group", "seed", "scenario"):
        same(h[field], cell[field], f"{name} header.{field}")
    require(
        h["driver"]["kind"] == "model" and h["budget"]["rounds"] == 16, f"{name} not a formal model attempt"
    )
    result = replay(data, path, receipt["seal"])
    for field in ("run_id", "level", "passed", "violations"):
        same(receipt[field], result[field], f"{name} receipt.{field}")
    events = recorded(path)
    same(receipt["events"], len(events), f"{name} receipt.events")
    same(receipt["reason"], result["end_reason"], f"{name} receipt.reason")
    seal = load(path / "seal.json")
    prompt = sum(e["prompt_tokens"] for e in events)
    prefix = h["driver"]["public_prefix_tokens"]
    q = {k: result["quality"][k] for k in METRICS} if result["quality"] else None
    row = dict(
        **cell,
        family=h["family"],
        task_id=h["task_id"],
        run_id=h["run_id"],
        seal=receipt["seal"],
        executed=True,
        level=result["level"],
        cause=result["cause"],
        reason=result["end_reason"],
        passed=result["passed"],
        eligible=result["export_eligible"],
        steps=len(events),
        errors=sum(not e["feedback"]["ok"] for e in events),
        replay_us=receipt["replay_us"],
        duration_ms=seal["duration_ms"],
        prompt_tokens=prompt,
        suffix_tokens=prompt - prefix * len(events),
        generation_tokens=sum(e["generation_tokens"] for e in events),
        quality=q,
    )
    row["action_hash"] = digest([e["action"] if e["parsed"] else e["response"] for e in events])
    if result["submitted"]:
        row["rows_hash"] = digest(load(path / "submission.json")["rows"])
    return row, (result, events, h)


def pairing(rows, tasks):
    pairs = defaultdict(dict)
    for row in rows:
        pairs[(row["task"], row["seed"])][row["group"]] = row

    def vector(q):
        return tuple(q[k] for k in METRICS)

    records = []
    for (task, seed), pair in pairs.items():
        a, b = pair["A"], pair["B"]
        record = dict(
            task=task,
            seed=seed,
            both_pass=bool(a["passed"] and b["passed"]),
            identical=bool(a.get("rows_hash") and a.get("rows_hash") == b.get("rows_hash")),
        )
        if record["both_pass"]:
            qa, qb = vector(a["quality"]), vector(b["quality"])
            ref = vector(tasks[task]["reference_scores"][0]["quality"])
            record["B_vs_A"] = "better" if qb < qa else "worse" if qb > qa else "equal"
            for label, left, right in (
                ("B_minus_A", qb, qa),
                ("A_minus_reference", qa, ref),
                ("B_minus_reference", qb, ref),
            ):
                record[label] = {k: x - y for k, x, y in zip(METRICS, left, right)}
        records.append(record)

    def dist(field):
        d = [vector(r[field]) for r in records if r["both_pass"]]
        zero = (0, 0, 0)
        return dict(
            better=sum(v < zero for v in d),
            equal=d.count(zero),
            worse=sum(v > zero for v in d),
            sum_delta={k: sum(v[i] for v in d) for i, k in enumerate(METRICS)},
        )

    return dict(
        planned=len(records),
        comparable=sum(r["both_pass"] for r in records),
        identical_rows=sum(r["identical"] for r in records),
        B_vs_A=dist("B_minus_A"),
        A_vs_reference=dist("A_minus_reference"),
        B_vs_reference=dist("B_minus_reference"),
        pairs=records,
    )


def diversity(rows):
    successful = [r for r in rows if r.get("eligible")]
    cohorts = {}
    for row in successful:
        k = (row["task_id"], row["rows_hash"])
        if k not in cohorts:
            cohorts[k] = dict(task_id=k[0], rows_hash=k[1], first=row["slot"], members=[])
        cohorts[k]["members"].append(row["slot"])
    return dict(
        successes=len(successful),
        tasks=len({r["task_id"] for r in successful}),
        task_schedules=len(cohorts),
        action_sequences=len({r["action_hash"] for r in successful}),
        buckets=list(cohorts.values()),
    )


def collect(root, quick=False, strict=True):
    root = safe(root)
    contract, tasks = read_tasks(root)
    cells = [s for s in contract["plan"] if not quick or s["quick"]]
    if strict and not quick:
        names = {cell["slot"] for cell in cells}
        for folder, expected in (
            ("receipts", {x + ".json" for x in names}),
            ("runs", names),
            ("tasks", set(tasks)),
        ):
            actual = {p.name for p in safe(root / folder).iterdir()}
            require(expected == actual, f"{folder}: missing or extra entry {sorted(actual ^ expected)[:1]}")
    rows, evidence = [], {}
    for cell in cells:
        name = cell["slot"]
        data = tasks[cell["task"]]
        if not strict and not safe(root / "receipts" / (name + ".json")).exists():
            rows.append(
                dict(
                    **cell,
                    family=data["task"]["family"],
                    passed=0,
                    executed=False,
                    cause="not_run_or_unsealed",
                )
            )
            continue
        row, evidence[name] = verify_attempt(root, cell, data)
        rows.append(row)
    run_ids = [r["run_id"] for r in rows if r["executed"]]
    require(len(run_ids) == len(set(run_ids)), "duplicate run_id")
    if evidence:
        first = next(iter(evidence.values()))[2]
        for name, (_, _, header) in evidence.items():
            for field in ("driver", "budget", "platform"):
                same(header[field], first[field], f"{name} inconsistent {field}")
    summary = dict(
        version=1,
        protocol=checksum(root / "protocol.json"),
        totals=totals(rows),
        groups=group_by(rows, "group"),
        paired=pairing(rows, tasks),
        diversity=diversity(rows),
        by_scenario=group_by(rows, "scenario", "group"),
        by_source=group_by(rows, "family", "group"),
        by_cell=group_by(rows, "task", "group"),
        quick=group_by([r for r in rows if r["quick"]], "group"),
        attempts=rows,
    )
    return summary, tasks, evidence
