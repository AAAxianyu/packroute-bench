"""Only a draft, visible order facts and permitted clock rules live here. No clean schedule or injector."""

import re
from pathlib import Path

from .common import Fault, canonical, digest, integer, loads, require
from .planning import key
from .workspace import mapping

PROMPT = Path(__file__).with_name("field_prompt.txt").read_text(encoding="utf8").strip()
TOOLS = ("check", "inspect", "edit", "submit")


def public_facts(data):
    p = data["problem"]
    event = p["event"] or {}
    cut = event.get("cut", 0)
    frozen = [list(key(r)) for r in p["old"] if r["start"] < cut]
    return dict(
        orders=p["orders"],
        cut=cut,
        frozen=frozen,
        cells=p["cells"],
        outage={f: event[f] for f in ("machine", "start", "end")} if event.get("kind") == "outage" else None,
    )


def earliest(facts, rows, job, pos, machine):
    """Search only the named resource; do not choose a machine or move any existing intervals."""
    n = job["order"]
    steps = job["steps"]
    d = steps[pos - 1]["durations"][machine]
    start = max(job["release"], facts["cut"])
    prev = rows.get((n, pos - 1))
    if pos > 1 and not prev:
        return None
    if prev:
        start = max(start, prev["end"])
    nxt = rows.get((n, pos + 1))
    blocked = [(r["start"], r["end"]) for k, r in rows.items() if r["machine"] == machine and k != (n, pos)]
    stop = facts["outage"]
    if stop and stop["machine"] == machine:
        blocked.append((stop["start"], stop["end"]))
    for a, b in sorted(blocked):
        if start + d <= a:
            break
        start = max(start, b)
    if nxt and start + d > nxt["start"]:
        return None
    return start


def audit_lines(facts, rows):
    """Public instrument readout in physical units, deliberately independent of evaluation and injection."""
    issues = []
    for j in facts["orders"]:
        n = j["order"]
        prev = None
        for s in j["steps"]:
            pos = s["position"]
            r = rows.get((n, pos))

            def record(code, actual, expected):
                issues.append(dict(order=n, position=pos, field=code, actual=actual, expected=expected))

            if r is None:
                record("row", 0, 1)
            else:
                if r["process"] != s["process"]:
                    record("process", r["process"], s["process"])
                d = s["durations"].get(r["machine"])
                if d is None:
                    record("machine", r["machine"], list(s["durations"]))
                elif r["end"] - r["start"] != d:
                    record("end", r["end"], r["start"] + d)
                if prev and prev["end"] > r["start"]:
                    record("precedence", r["start"], prev["end"])
            prev = r
    by_machine = {}
    for r in sorted(rows.values(), key=lambda x: (x["start"], x["order"], x["position"])):
        m = r["machine"]
        if m in by_machine and by_machine[m] > r["start"]:
            issues.append(
                dict(
                    order=r["order"],
                    position=r["position"],
                    field="occupied",
                    actual=r["start"],
                    expected=by_machine[m],
                )
            )
        by_machine[m] = max(r["end"], by_machine.get(m, 0))
    return issues


def present(arm, issues, location=False):
    """A is a row log with a single schema. B names the same ordered fields on every record."""
    fields = ("order", "position") if location else ("order", "position", "field", "actual", "expected")
    if arm == "A":
        return {"columns": list(fields), "rows": [[r[k] for k in fields] for r in issues]}
    return [dict(zip(fields, (r[k] for k in fields))) for r in issues]


def ref_at(facts, job, pos, row):
    step = job["steps"][pos - 1]
    result = dict(
        order=job["order"],
        position=pos,
        current=row,
        route=job["source"]["route"],
        order_cell=job["source"]["order"],
        product=job["product"],
        expected_process=step["process"],
        colors=job["colors"],
        times=step["durations"],
    )
    if row and row["machine"] in facts["cells"]:
        result["speed_cell"] = facts["cells"][row["machine"]]["MinSpeed"]
    return result


class Desk:
    def __init__(self, facts, draft, arm):
        require(arm in ("A", "B"), "arm must be A or B")
        self.facts = facts
        self.arm = arm
        self.jobs = {j["order"]: j for j in facts["orders"]}
        self.rows = mapping(draft)
        self.version = 0
        self.submitted = False
        self.checked = None
        self.report = None
        self.seen = None

    def snapshot(self):
        return dict(
            rows=[self.rows[k] for k in sorted(self.rows)],
            revision=self.version,
            submitted=self.submitted,
            checked=self.checked,
            issues=self.report,
            inspection=self.seen,
        )

    def status(self):
        return (
            "not_checked"
            if self.checked is None
            else ("outdated" if self.checked != self.version else ("clear" if not self.report else "issues"))
        )

    def request(self, events, remaining, tokens, recent=2):
        history = (
            [
                {"action": e["action"], "error": e["reply"].get("error"), "changed": bool(e["changes"])}
                for e in events[-recent:]
            ]
            if recent
            else []
        )
        payload = dict(rounds_left=remaining, tokens_left=tokens, revision=self.version, history=history)
        status = self.status()
        if self.seen is not None:
            headline = "One position inspected. The current worksheet facts are below."
            payload["inspection"] = self.seen
        elif status == "issues":
            headline = "The audit found conflicts. The following locations have NOT been inspected yet."
            payload["mismatches"] = present(self.arm, self.report[:12], True)
        elif status == "clear":
            headline = "All checks passed. The draft is ready for delivery."
            payload["mismatches"] = []
        else:
            headline = "This draft has not been checked. Its defects are unknown."
        message = canonical(payload) + "\n" + headline + " Return one action."
        return [dict(role="system", content=PROMPT), dict(role="user", content=message)]

    def apply(self, a):
        require(not self.submitted, "already submitted")
        require(type(a) is dict and a.get("tool") in TOOLS, "choose exactly one allowed tool")
        tool = a["tool"]
        if tool in ("check", "submit"):
            require(set(a) == {"tool"}, "unexpected arguments")
            if tool == "submit":
                self.submitted = True
                return dict(submitted=True, revision=self.version)
            self.checked = self.version
            self.report = audit_lines(self.facts, self.rows)
            self.seen = None
            return dict(count=len(self.report), findings=present(self.arm, self.report[:12], True))
        n, i = a.get("order"), a.get("position")
        require(
            integer(n, 1) and n in self.jobs and integer(i, 1, len(self.jobs[n]["steps"])),
            "unknown order or position",
        )
        job = self.jobs[n]
        step = job["steps"][i - 1]
        row = self.rows.get((n, i))
        fields = {"tool", "order", "position"}
        if tool == "inspect":
            require(set(a) == fields, "unexpected inspect arguments")
            info = ref_at(self.facts, job, i, row)
            if row is None:
                info["free_start"] = {
                    m: earliest(self.facts, self.rows, job, i, m) for m in sorted(step["durations"])
                }
            info["mismatches"] = present(
                self.arm, [x for x in audit_lines(self.facts, self.rows) if key(x) == (n, i)]
            )
            self.seen = info
            return info
        require([n, i] not in self.facts["frozen"], "started operation is frozen")
        mode = a.get("mode")
        require(mode in ("insert", "end", "label", "move"), "edit mode must be insert, end, label or move")
        fields.add("mode")
        if mode in ("insert", "move"):
            fields.add("machine")
            if "start" in a:
                fields.add("start")
            require(
                set(a) == fields and type(a["machine"]) is str and a["machine"] in step["durations"],
                "name exactly one eligible machine",
            )
            require(
                (row is None) == (mode == "insert"), "insert requires absent row, move requires existing row"
            )
            m = a["machine"]
            t = a.get("start", earliest(self.facts, self.rows, job, i, m))
            duration = step["durations"][m]
            require(
                integer(t, max(self.facts["cut"], job["release"]), 2**53 - 1 - duration),
                "invalid or unavailable start",
            )
            stop = self.facts["outage"]
            require(
                not (stop and stop["machine"] == m and t < stop["end"] and t + duration > stop["start"]),
                "machine unavailable",
            )
            new = dict(
                order=n,
                position=i,
                process=step["process"] if row is None else row["process"],
                machine=m,
                start=t,
                end=t + duration,
            )
        else:
            require(
                set(a) in (fields, fields | {mode}) and row is not None,
                "end or label accepts only the optional same-name field on an existing row",
            )
            if mode == "label":
                code = a.get("label", step["process"])
                require(
                    type(code) is str and re.fullmatch("[A-Za-z0-9_.]{1,32}", code), "invalid process label"
                )
                new = dict(row, process=code)
            else:
                end = a.get("end", row["start"] + step["durations"][row["machine"]])
                require(integer(end, row["start"] + 1), "end must be an absolute tick strictly after start")
                new = dict(row, end=end)
        require(new != row, "unchanged row")
        self.rows[n, i] = new
        self.version += 1
        self.seen = None
        return dict(written=new, revision=self.version)

    def step(self, raw, stop, seq):
        before = digest(self.snapshot())
        old = self.rows.copy()
        action = None
        parsed = False
        try:
            require(stop == "stop", f"response stopped: {stop}")
            action = loads(raw)
            parsed = True
            result = self.apply(action)
            reply = dict(ok=True, result=result)
        except Fault as exc:
            reply = dict(ok=False, error=str(exc)[:160])
        changes = [
            dict(key=list(k), before=old.get(k), after=self.rows.get(k))
            for k in sorted(old.keys() | self.rows.keys())
            if old.get(k) != self.rows.get(k)
        ]
        return dict(
            seq=seq,
            response=raw,
            action=action,
            parsed=parsed,
            reply=reply,
            changes=changes,
            stop=stop,
            before=before,
            after=digest(self.snapshot()),
            artifact="submission.json" if self.submitted else None,
        )
