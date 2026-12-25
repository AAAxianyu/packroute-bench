"""Isolated one-shot fault localization. No change to the paired task interface or tool source."""

from pathlib import Path
from time import monotonic
from uuid import uuid4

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
    loads,
    require,
    safe,
    same,
    save,
)
from .engine import BUDGET, MODEL, PARAMETERS, REVISION, WEIGHT, LocalModel
from .judge import evaluate
from .planning import arrange, key
from .trace import implementation, now, recorded, replay
from .workspace import mapping

PROMPT = Path(__file__).with_name("repair.txt").read_text(encoding="utf8").strip()
PRIOR = "tarigan-base-A-17"
FAULTS = [
    {"key": [13, 3], "rule": "coverage", "edit": "drop"},
    {"key": [3, 1], "rule": "duration", "edit": "end minus one tick"},
]


def setup(evidence):
    root = safe(evidence)
    data = open_task(root / "tasks" / "tarigan-base")
    prior = root / "runs" / PRIOR
    anchor = load(root / "receipts" / (PRIOR + ".json"))["seal"]
    original = load(prior / "submission.json")
    verified = replay(data, prior, anchor)
    require(
        verified["passed"] and load(prior / "header.json")["driver"]["kind"] == "model",
        "invalid previous run",
    )
    damaged = [
        dict(r, end=r["end"] - 1) if key(r) == (3, 1) else r for r in original["rows"] if key(r) != (13, 3)
    ]
    initial = evaluate(data["task"], data["audit"], candidate(data["task"], damaged))
    require(
        {(tuple(e["key"]), e["rule"]) for e in initial["evidence"]}
        == {(tuple(f["key"]), f["rule"]) for f in FAULTS},
        "fault injection changed",
    )
    contract = dict(
        version=1,
        experiment="local-repair-v1",
        separate_from_matrix=True,
        prior=PRIOR,
        prior_seal=anchor,
        prior_submission_sha256=checksum(prior / "submission.json"),
        task_id=data["task"]["id"],
        seed=17,
        budget=BUDGET,
        model=MODEL,
        revision=REVISION,
        weights=WEIGHT,
        decoding=PARAMETERS,
        cache="disabled",
        prompt=PROMPT,
        injection=FAULTS,
        implementation=implementation(),
        repair_code=checksum(Path(__file__)),
        damaged=digest(damaged),
    )
    return contract, data, original["rows"], damaged, initial


class Station:
    def __init__(self, data, draft):
        self.data = data
        self.state = dict(rows=draft, checked=False, inspected=[], repaired=[], submitted=False)

    def verdict(self):
        return evaluate(
            self.data["task"], self.data["audit"], candidate(self.data["task"], self.state["rows"])
        )

    def issues(self):
        if not self.state["checked"]:
            return None
        return [
            dict(order=e["key"][0], position=e["key"][1], rule=e["rule"]) for e in self.verdict()["evidence"]
        ]

    def request(self, events, used):
        payload = dict(
            rounds_left=BUDGET["rounds"] - len(events),
            generation_left=BUDGET["generated"] - used,
            open_issues=self.issues(),
            inspected=self.state["inspected"],
            repaired=self.state["repaired"],
            last_feedback=events[-1]["feedback"] if events else None,
        )
        return [dict(role="system", content=PROMPT), dict(role="user", content=canonical(payload))]

    def apply(self, a):
        require(type(a) is dict and "tool" in a, "expected action object")
        tool = a["tool"]
        if tool == "check" and set(a) == {"tool"}:
            self.state["checked"] = True
            return dict(issues=self.issues())
        if tool == "submit" and set(a) == {"tool"}:
            self.state["submitted"] = True
            return dict(submitted=True)
        expected = {"tool", "order", "position"}
        require(self.state["checked"], "check first")
        require(
            tool in ("inspect", "repair")
            and set(a) == (expected if tool == "inspect" else expected | {"rule"}),
            "use a single order and position",
        )
        j, i = a["order"], a["position"]
        require(integer(j, 1) and integer(i, 1), "key must be numeric")
        p = self.data["problem"]
        job = next((x for x in p["orders"] if x["order"] == j), None)
        require(job and i <= len(job["steps"]), "unknown operation")
        k = [j, i]
        if tool == "inspect":
            if k not in self.state["inspected"]:
                self.state["inspected"].append(k)
            op = job["steps"][i - 1]
            return dict(
                order=j,
                position=i,
                source=job["source"],
                expected=op,
                machine_cells={m: p["cells"][m]["MinSpeed"] for m in op["durations"]},
                current=mapping(self.state["rows"]).get((j, i)),
            )
        require(k in self.state["inspected"], "inspect this key first")
        # A named edit is allowed even on the wrong row. The final judge checks collateral changes.
        require(type(a["rule"]) is str and len(a["rule"]) <= 32, "name the diagnostic rule")
        self.state["rows"] = arrange(p, self.state["rows"], {j})
        self.state["repaired"].append(dict(order=j, position=i, rule=a["rule"]))
        return dict(replanned=j, issues=self.issues())

    def step(self, raw, stop, seq):
        old_hash = digest(self.state)
        old = mapping(self.state["rows"])
        result, err, a = {}, None, None
        try:
            require(stop == "stop", f"response stopped: {stop}")
            a = loads(raw)
            result = self.apply(a)
        except Fault as exc:
            err = str(exc)[:200]
        after = mapping(self.state["rows"])
        delta = [
            dict(key=list(k), before=old.get(k), after=after.get(k))
            for k in sorted(old.keys() | after.keys())
            if old.get(k) != after.get(k)
        ]
        feedback = dict(
            ok=err is None,
            result=result,
            error=err,
            status={
                "orders_needing_repair": len({x["order"] for x in self.issues()})
                if self.state["checked"]
                else None
            },
        )
        return dict(
            seq=seq,
            action=a,
            response=raw,
            stop=stop,
            before=old_hash,
            after=digest(self.state),
            feedback=feedback,
            changes=delta,
            artifact="submission.json" if self.state["submitted"] else None,
        )


def infer(driver, request, remaining):
    """Full prompt, with NO prefix cache. This prompt differs from the main experiment."""
    ids = driver.tokenizer.apply_chat_template(request, tokenize=True, add_generation_prompt=True)
    limit = min(BUDGET["response"], remaining)
    require(len(ids) + limit <= BUDGET["context"], "repair context limit")
    text = []
    for item in driver.stream(
        driver.model, driver.tokenizer, prompt=ids, sampler=driver.sampler, max_tokens=limit
    ):
        text.append(item.text)
        if monotonic() - driver.started > BUDGET["soft_seconds"]:
            break
    require(int(item.prompt_tokens) == len(ids), "full prompt accounting mismatch")
    return "".join(text), item.finish_reason or "timeout", len(ids), int(item.generation_tokens)


def finalize(station, original, initial, reason, events):
    s = station.state
    original_map, fixed = mapping(original), mapping(s["rows"])
    untouched = all(original_map[k] == fixed.get(k) for k in original_map if k[0] not in (3, 13))
    repairs = s["repaired"]
    targets = [dict(order=x["key"][0], position=x["key"][1], rule=x["rule"]) for x in FAULTS]
    localized = [x for x in targets if x in repairs]
    exact = len(localized) == len(targets) and len(repairs) == len(targets)
    actions = {tuple(c["key"]): e["seq"] for e in events for c in e["changes"]}
    if s["submitted"]:
        actions["submit"] = len(events)
    result = evaluate(
        station.data["task"],
        station.data["audit"],
        candidate(station.data["task"], s["rows"]),
        s["submitted"],
        actions,
    )
    changed = [
        list(k) for k in sorted(original_map.keys() | fixed.keys()) if original_map.get(k) != fixed.get(k)
    ]
    return dict(
        version=1,
        reason=reason,
        localized=localized,
        expected=targets,
        diagnoses_exact=exact,
        untouched_orders_preserved=untouched,
        changed_against_clean=changed,
        restored_changes=sum(len(e["changes"]) for e in events),
        before=initial,
        business=result,
        passed=bool(exact and untouched and result["passed"]),
        steps=len(events),
    )


def process(evidence, dest, model=None):
    creating = model is not None
    root = fresh(dest) if creating else safe(dest)
    contract, data, original, damaged, initial = setup(evidence)
    station = Station(data, damaged)
    if creating:
        save(root / "protocol.json", contract, True)
        save(root / "damaged.json", candidate(data["task"], damaged), True)
        driver = LocalModel(model)
        header = dict(
            version=1,
            run_id=uuid4().hex,
            start=now(),
            driver=dict(driver.identity, public_prefix_tokens=0),
            protocol=digest(contract),
            task_id=contract["task_id"],
            scenario="base",
            group="repair",
            seed=17,
        )
        save(root / "header.json", header, True)
        driver.start(17)
        journal = (root / "events.jsonl").open("x", encoding="utf-8")
    else:
        same(load(root / "protocol.json"), contract, "repair protocol")
        same(load(root / "damaged.json"), candidate(data["task"], damaged), "repair initial")
        header = load(root / "header.json")
        same(header["protocol"], digest(contract), "header protocol")
        require(
            header["driver"]["kind"] == "model"
            and header["driver"]["public_prefix_tokens"] == 0
            and header["driver"]["weights"] == WEIGHT
            and header["seed"] == 17,
            "repair model identity",
        )
        entries = recorded(root)
        seal = load(root / "seal.json")
        check_index(root, seal["files"], {"seal.json"})
        require(len(entries) <= 16, "repair over budget")
    chain = digest(header)
    events = []
    used = 0
    reason = "round_limit"
    try:
        for seq in range(1, 17):
            request = loads(canonical(station.request(events, used)))
            if creating:
                t = monotonic()
                try:
                    raw, stop, inp, out = infer(driver, request, 2560 - used)
                except Exception as exc:
                    save(root / "fault.json", dict(seq=seq, kind="environment", error=type(exc).__name__))
                    reason = "environment"
                    break
                ms = round(1000 * (monotonic() - t))
            else:
                if seq > len(entries):
                    require(load(root / "fault.json")["seq"] == seq, "repair missing events")
                    reason = "environment"
                    break
                ent = entries[seq - 1]
                raw, stop, inp, out, ms = [
                    ent[k] for k in ("response", "stop", "prompt_tokens", "generation_tokens", "elapsed_ms")
                ]
            require(
                integer(inp, 1) and integer(out, 1, 160) and inp + out <= 4096 and used + out <= 2560,
                "repair token bounds",
            )
            used += out
            event = station.step(raw, stop, seq)
            event.update(
                previous=chain, request=request, prompt_tokens=inp, generation_tokens=out, elapsed_ms=ms
            )
            chain = digest(event)
            event["hash"] = chain
            if creating:
                journal.write(canonical(event) + "\n")
                journal.flush()
            else:
                same(event, ent, f"repair action {seq}")
            events.append(event)
            if station.state["submitted"]:
                reason = "submitted"
                break
            if stop == "timeout" or used >= 2560:
                reason = "timeout" if stop == "timeout" else "generation_limit"
                break
    finally:
        if creating:
            journal.close()
    result = finalize(station, original, initial, reason, events)
    items = {"result": result, "draft": dict(draft=station.state["rows"])}
    if station.state["submitted"]:
        items["submission"] = candidate(data["task"], station.state["rows"])
    for name, item in items.items():
        path = root / (name + ".json")
        if creating:
            save(path, item, True)
        else:
            same(load(path), item, "repair " + name)
    terminal = dict(version=1, chain=chain, events=len(events), final=digest(station.state), reason=reason)
    if creating:
        save(root / "seal.json", dict(terminal, files=inventory(root)), True)
    else:
        require(len(entries) == len(events), "trailing repair events")
        same({k: v for k, v in seal.items() if k != "files"}, terminal, "repair termination")
    return {k: v for k, v in result.items() if k not in ("before", "business")}
