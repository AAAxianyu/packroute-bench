"""Deterministic action state machine. Only compact observations are passed to the model."""

from pathlib import Path

from .bundle import public_problem
from .common import Fault, canonical, digest, integer, loads, require
from .planning import arrange, grouped, key

PROMPT = Path(__file__).with_name("prompt.txt").read_text(encoding="utf8").strip()


def mapping(rows):
    return {key(r): r for r in rows}


class Workspace:
    def __init__(self, data, group):
        self.problem = data["problem"]
        self.public = public_problem(self.problem)
        self.state = data["initial"].copy()
        self.history = []
        self.group = group
        self.actions = {}

    @property
    def view(self):
        return self.problem if self.state["notice_read"] else self.public

    @property
    def pending(self):
        return bool(self.problem["event"] and not self.state["notice_read"])

    def status(self):
        p, rows = self.view, self.state["draft"]
        index = mapping(rows)
        batches = grouped(p)
        event = p["event"] or {}
        missing, conflicts, late, details = [], [], [], []
        for job in p["orders"]:
            n = job["order"]
            for step in job["steps"]:
                row = index.get((n, step["position"]))
                if row is None:
                    missing.append(n)
                    details.append([n, step["position"], step["process"], "missing", job["due"]])
                    break
                if (
                    event.get("kind") == "outage"
                    and row["machine"] == event["machine"]
                    and row["start"] < event["end"]
                    and row["end"] > event["start"]
                ):
                    conflicts.append(n)
                    details.append(
                        [n, row["position"], row["process"], row["machine"], row["start"], row["end"]]
                    )
                    break
            else:
                if row["end"] > job["due"]:
                    late.append([n, row["end"] - job["due"]])
        need = sorted(set(missing + conflicts))
        summary = dict(
            pending_notice=self.pending,
            scheduled_steps=len(rows),
            batches={str(i): len(ids) for i, ids in batches.items()},
            pending_batches=[i for i, ids in batches.items() if set(ids) & set(need)],
            orders_needing_repair=len(need),
            conflict_orders=conflicts[:10],
            missing_orders=missing[:10],
            late_count=len(late),
            revision=self.state["revision"],
        )
        if event:
            summary["event"] = event
        if self.group == "B":
            summary["step_diagnostics"] = details[:3]
            summary["late_ticks_by_order"] = late[:3]
        return summary

    def inspect(self, args):
        require(len(args) == 1, "use one filter")
        field, val = next(iter(args.items()))
        p = self.view
        if field == "machine":
            require(type(val) is str and val in p["machines"], "unknown machine")
            return dict(machine=p["machines"][val], cells=p["cells"][val])
        require(field in {"order", "product", "route"} and integer(val, 1), "invalid filter")
        jobs = [j for j in p["orders"] if j[field] == val]
        require(jobs, "no match")
        j = jobs[0]
        return dict(
            matches=len(jobs),
            first={**j, "steps": j["steps"][:5]},
            intervals=[r for r in self.state["draft"] if r["order"] == j["order"]][:5],
        )

    def apply(self, action):
        require(type(action) is dict and type(action.get("tool")) is str, "one action object required")
        args = action.copy()
        tool = args.pop("tool")
        if tool == "inspect":
            return self.inspect(args)
        if tool != "plan":
            require(not args, "unexpected arguments")
        if tool == "status":
            return {}
        if tool == "notice":
            require(self.pending, "no pending notice")
            self.state["notice_read"] = True
            return {"received": self.problem["event"]["kind"]}
        require(not self.pending, "read notice first")
        if tool == "submit":
            self.state["submitted"] = True
            return {"submitted": True}
        if tool == "undo":
            require(self.history, "no plan to revert")
            self.state["draft"] = self.history.pop()
            self.state["revision"] += 1
            return {"reverted": True}
        require(tool == "plan", "unknown tool")
        require(
            set(args) in ({"batch", "sort", "choose"}, {"orders", "sort", "choose"}),
            "plan needs batch or orders, sort and choose",
        )
        require(
            args["sort"] in ("due", "release", "length") and args["choose"] in ("finish", "speed", "start"),
            "invalid sort or choose",
        )
        batches = grouped(self.view)
        if "batch" in args:
            batch = args["batch"]
            require(integer(batch, 1) and batch in batches, "unknown batch")
            ids = batches[batch]
        else:
            ids = args["orders"]
            require(
                type(ids) is list
                and 1 <= len(ids) <= 10
                and all(integer(x, 1) for x in ids)
                and len(set(ids)) == len(ids)
                and set(ids) <= {j["order"] for j in self.view["orders"]},
                "use 1–10 unique known order IDs",
            )
        before = self.state["draft"]
        result = arrange(self.view, before, set(ids), args["sort"], args["choose"])
        self.history.append(before)
        self.state.update(draft=result, revision=self.state["revision"] + 1)
        return dict(selected=ids, scheduled=sum(r["order"] in ids for r in result))

    def step(self, raw, number, stop):
        old_hash = digest(self.state)
        old = mapping(self.state["draft"])
        action, error, parsed, result = None, None, False, {}
        try:
            require(stop == "stop", f"response stopped: {stop}")
            action = loads(raw)
            parsed = True
            result = self.apply(action)
        except Fault as exc:
            error = str(exc)[:200]
        new = mapping(self.state["draft"])
        changes = []
        for k in sorted(old.keys() | new.keys()):
            if old.get(k) != new.get(k):
                changes.append(dict(key=list(k), before=old.get(k), after=new.get(k)))
                self.actions[k] = number
        if self.state["submitted"]:
            self.actions["submit"] = number
        feedback = dict(
            ok=error is None, result=result, error=error, changed=len(changes), status=self.status()
        )
        return dict(
            seq=number,
            response=raw,
            parsed=parsed,
            action=action,
            feedback=feedback,
            before=old_hash,
            after=digest(self.state),
            changes=changes,
            artifact="submission.json" if self.state["submitted"] else None,
        )

    def request(self, events, remaining, tokens, recent=2):
        history = (
            [
                dict(action=e["action"], error=e["feedback"]["error"], changed=len(e["changes"]))
                for e in events[-recent:]
            ]
            if recent
            else []
        )
        content = dict(rounds_left=remaining, generation_left=tokens, history=history, current=self.status())
        if events and recent:
            content["last_result"] = events[-1]["feedback"]["result"]
        return [dict(role="system", content=PROMPT), dict(role="user", content=canonical(content))]
