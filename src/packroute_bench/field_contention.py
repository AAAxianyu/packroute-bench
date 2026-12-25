"""Find a two-operation scheduling trap. The search is isolated from both public-message policies."""

from itertools import combinations
from pathlib import Path

from .bundle import open_task
from .common import (
    canonical,
    check_index,
    checksum,
    fresh,
    inventory,
    load,
    loads,
    require,
    safe,
    same,
    save,
    write,
)
from .field_case import create, open_case, read_plan
from .field_interact import interaction
from .field_interact import verify as verify_exchange
from .field_policy import source_policy
from .field_score import assess
from .field_tools import Desk, earliest, public_facts
from .field_trace import replay
from .planning import key
from .workspace import mapping

VERSION = "two-windows/1"
LIMIT = 40000
POLICIES = ("greedy", "scarce")


def locate(data, plan):
    facts = public_facts(data)
    require(data["task"]["scenario"] == "base", "仅支持基础排程 base", "materials")
    jobs = {j["order"]: j for j in facts["orders"]}
    rows = mapping(plan["rows"])
    times = {
        k: jobs[k[0]]["steps"][k[1] - 1]["durations"] for k in sorted(rows) if k[1] < len(jobs[k[0]]["steps"])
    }
    require(
        len(times) <= 400 and all(len(v) <= 16 for v in times.values()),
        "搜索限定为最多 400 个非末道位置，每处最多 16 台合格设备",
        "materials",
    )

    def options(k, draft):
        result = []
        for machine, d in times[k].items():
            t = earliest(facts, draft, jobs[k[0]], k[1], machine)
            if t is not None:
                result.append((t + d, t, machine))
        return sorted(result)

    def remaining(a, slot, b, draft):
        end, start, m = slot
        changed = draft.copy()
        changed[a] = dict(order=a[0], position=a[1], start=start, end=end, machine=m)
        return options(b, changed)

    candidates = [
        (a, b) for a, b in combinations(times, 2) if a[0] != b[0] and times[a].keys() & times[b].keys()
    ]
    for n, (a, b) in enumerate(candidates[:LIMIT], 1):
        draft = rows.copy()
        del draft[a], draft[b]
        x, y = options(a, draft), options(b, draft)
        if not y or len(x) <= len(y):
            continue
        start = min(x, key=lambda row: (row[1], row[2]))
        if remaining(a, x[0], b, draft) or remaining(a, start, b, draft) or not remaining(b, y[0], a, draft):
            continue
        event = dict(version=1, edits=[dict(order=k[0], position=k[1], kind="missing") for k in (a, b)])
        return dict(
            event=event,
            candidates=len(candidates),
            examined=n,
            limit=LIMIT,
            first_finish=list(x[0]),
            first_start=list(start),
            criteria="both orders blocked by greedy, scarce first feasible",
        )
    require(
        False,
        f"检查了 {min(len(candidates), LIMIT)} 对，未找到顺序贪心两种规则均封死且先补稀缺任务能解的案例。可换其他合法计划。",
        "materials",
    )


class Policy:
    """No workspace, file paths, source plans or operation IDs are passed to this controller."""

    def __init__(self, mode):
        require(mode in POLICIES, "unknown controller")
        self.mode = mode
        self.queue = []
        self.observed = []

    def choose(self, messages):
        user = loads(messages[1]["content"].split("\n", 1)[0])
        if "mismatches" in user:
            self.observed = []
            self.queue = list(user["mismatches"])
            if not self.queue:
                return dict(tool="submit")
            return dict(tool="inspect", **self.queue.pop(0))
        if "inspection" not in user:
            return dict(tool="check")
        info = user["inspection"]
        choices = sorted(
            (start + info["times"][machine], start, machine)
            for machine, start in info["free_start"].items()
            if start is not None
        )
        self.observed.append((len(choices), info, choices))
        if self.mode == "scarce" and self.queue:
            return dict(tool="inspect", **self.queue.pop(0))
        _, job, gaps = min(self.observed, key=lambda r: r[0])
        if not gaps:
            return dict(tool="submit")
        return dict(
            tool="edit", mode="insert", order=job["order"], position=job["position"], machine=gaps[0][2]
        )


def branch(case, choices):
    """Reapply an explicit user path through the same allowed edits. No browser-side solver."""
    w = Desk(case["facts"], case["draft"], "B")
    events = []

    def act(tool, **args):
        e = w.step(canonical(dict(tool=tool, **args)), "stop", len(events) + 1)
        require(e["reply"]["ok"], "invalid selection in branch", "scorer")
        events.append(e)
        return e["reply"]["result"]

    pending = act("check")["findings"]
    for order, position, machine in choices:
        act("inspect", order=order, position=position)
        act("edit", order=order, position=position, machine=machine, mode="insert")
        pending = act("check")["findings"]
    options = [act("inspect", **item) for item in pending]
    act("submit")
    verdict = assess(case, w.snapshot(), events, "submitted")
    return dict(
        options=options,
        changes=[e["changes"][0]["after"] for e in events if e["changes"]],
        actions=[e["action"] for e in events],
        complete=verdict["complete"],
        feasible=verdict["feasible"],
        hits=verdict["hits"],
        untouched=verdict["untouched"],
        artifact=verdict["artifact_hash"],
        reasons=verdict["failures"],
    )


def graph(case):
    initial = branch(case, [])
    jobs = {j["order"]: j for j in case["facts"]["orders"]}
    drafts = mapping(case["draft"])
    windows = []
    branches = []
    for opt in initial["options"]:
        n, i = key(opt)
        prev = drafts.get((n, i - 1))
        windows.append(
            dict(
                order=n,
                position=i,
                ready=max(jobs[n]["release"], prev["end"] if prev else 0),
                deadline=drafts[n, i + 1]["start"],
                next=drafts[n, i + 1],
                previous=prev,
            )
        )
        for machine, t in opt["free_start"].items():
            if t is None:
                continue
            move = (n, i, machine)
            result = branch(case, [move])
            second = result["options"][0]
            rest = []
            for m, start in second["free_start"].items():
                if start is None:
                    continue
                finish = branch(case, [move, (*key(second), m)])
                require(finish["complete"], "unverified continuation", "scorer")
                rest.append(finish)
            branches.append(dict(first=result, continuations=rest))
    require(
        any(r["continuations"] for r in branches) and any(not r["continuations"] for r in branches),
        "task must contain a blocked and a feasible path",
        "scorer",
    )
    return dict(windows=windows, initial=initial, branches=branches)


def evidence(case, root):
    scripts = {}
    for name in POLICIES:
        path = root / name
        rec = verify_exchange(root / "case", path)
        result = replay(case, path / "run", rec["seal"])
        agent = Policy(name)
        for event in result["events"]:
            same(event["action"], agent.choose(event["request"]), name + " public policy")
        require(
            rec["complete"] == (name == "scarce")
            and rec["hits"] == (2 if name == "scarce" else 1)
            and not rec["invalid"],
            "control failed: " + name,
            "scorer",
        )
        scripts[name] = dict(receipt=rec, events=result["events"], score=result["score"])
    return dict(
        version=VERSION,
        training=False,
        driver="public-observation scripts",
        selected_example=True,
        private=not source_policy(case["data"]["audit"])["eligible_source"],
        source=case["data"]["audit"]["source"],
        case_id=case["manifest"]["id"],
        scripts=scripts,
        graph=graph(case),
    )


def page(data):
    base = Path(__file__).with_name("field_report.html").read_text(encoding="utf-8")
    style = base.split("<style>")[1].split("</style>")[0]
    template = Path(__file__).with_name("contention.html").read_text(encoding="utf-8")
    encoded = canonical(data).replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return template.replace("__CSS__", style).replace("__EXAMPLE__", encoded)


def generate(task, out, plan=None):
    data = open_task(task)
    found = locate(data, read_plan(plan, data))
    root = fresh(out)
    save(root / "event.json", found["event"], True)
    case = create(task, root / "case", plan, event=root / "event.json", data=data)
    for name in POLICIES:
        interaction(root / "case", root / name, arm="B", policy=Policy(name))
    comparison = dict(selection=found, **evidence(case, root))
    save(root / "comparison.json", comparison, True)
    write(root / "index.html", page(comparison))
    save(root / "index.json", inventory(root), True)
    return verify(root, checksum(root / "index.json"))


def verify(path, anchor=None):
    root = safe(path)
    sha = checksum(root / "index.json")
    if anchor is not None:
        same(sha, anchor, "contention index")
    check_index(root, load(root / "index.json"), {"index.json"})
    case = open_case(root / "case")
    found = locate(case["data"], case["clean"])
    same(found["event"], load(root / "event.json"), "selected pair")
    same(found["event"], case["event"], "selected case")
    data = dict(selection=found, **evidence(case, root))
    same(load(root / "comparison.json"), data, "verified branches and controls")
    same((root / "index.html").read_text(encoding="utf-8"), page(data), "contention page")
    return dict(
        version=VERSION,
        verified=True,
        training=False,
        anchor=sha,
        candidates=found["candidates"],
        examined=found["examined"],
        pair=[list(key(e)) for e in found["event"]["edits"]],
        outcomes={k: x["receipt"] for k, x in data["scripts"].items()},
        html="index.html",
    )
