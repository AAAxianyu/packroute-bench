"""Second experiment. Preserve the Desk message and the exact inference request independently."""

import os
import sys
from pathlib import Path
from time import monotonic
from uuid import uuid4

from .bundle import candidate
from .common import (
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
from .engine import BUDGET
from .field_batch import assert_separate, config, normalized
from .field_case import KINDS, create, open_case
from .field_model import FieldModel
from .field_policy import validate_source
from .field_score import assess, decision
from .field_tools import Desk
from .field_trace import close_reason, expectation, lock, receipt, validate_driver
from .trace import now, recorded

VERSION = "inspection-view/1"
DAMAGE = 29


def render_request(messages, view):
    """Only inspect the serialized user message. No workspace, event, original or suggested action."""
    require(view in ("B", "C"), "unknown contrast view")
    if view == "B":
        return messages
    user = messages[1]["content"]
    info = loads(user.split("\n", 1)[0]).get("inspection", {})
    notes = []
    for item in info.get("mismatches", []):
        name, actual, expected = item["field"], item["actual"], item["expected"]
        if name == "row" and actual == 0 and expected == 1:
            notes.append("The operation row is missing. This position has 0 rows and requires 1.")
        else:
            noun = {
                "process": "process code",
                "end": "absolute finish time in ticks",
                "machine": "machine",
                "precedence": "start time after the preceding operation",
                "occupied": "machine availability time",
            }.get(name, name)
            notes.append(f"Recorded {noun}: {actual}. Expected: {expected}.")
    if not notes:
        return messages
    return [messages[0], dict(role="user", content=user + "\n" + " ".join(notes))]


class View:
    def __init__(self, desk, arm):
        self.desk, self.arm = desk, arm

    def request(self, events, remaining, tokens, recent=2):
        self.original = self.desk.request(events, remaining, tokens, recent)
        self.recent = recent
        self.visible = render_request(self.original, self.arm)
        return self.visible


def view_lock():
    return dict(
        version=VERSION,
        core=lock(),
        module=checksum(Path(__file__)),
        injection=DAMAGE,
        views=["B", "C"],
        seeds=[107, 149],
        pilot=dict(kinds=["missing", "mixed"], seeds=[103], views=["C"]),
        difference="C adds a deterministic restatement of inspection mismatches to the current user message only",
        retries=0,
        training=False,
    )


def settings(pilot):
    conf = view_lock()
    return conf["pilot"] if pilot else dict(kinds=list(KINDS), seeds=conf["seeds"], views=conf["views"])


def protocol(sources, anchors, pilot):
    assert_separate(sources)
    require(type(pilot) is bool and sources, "invalid contrast configuration")
    plan = []
    cfg = settings(pilot)
    for src, item in sorted(sources.items()):
        require(item["split"] == ("development" if pilot else "heldout"), "wrong source split for contrast")
        for kind in cfg["kinds"]:
            case = src + "-" + kind
            for seed in cfg["seeds"]:
                for view in cfg["views"]:
                    plan.append(
                        dict(
                            slot=f"{case}-{view}-{seed}",
                            case=case,
                            source=src,
                            kind=kind,
                            split=item["split"],
                            arm=view,
                            seed=seed,
                        )
                    )
    return dict(version=VERSION, plan=plan, lock=view_lock(), pilot=pilot, cases=anchors, sources=sources)


def prepare(suite, out, pilot=False):
    sources, loaded = config(suite)
    root = fresh(out)
    anchors = {}
    manifest = protocol(sources, anchors, pilot)
    for folder in ("cases", "runs", "receipts"):
        fresh(root / folder)
    for s in manifest["plan"]:
        name = s["case"]
        if name in anchors:
            continue
        task, plan, data = loaded[s["source"]]
        dest = root / "cases" / name
        create(task, dest, plan, s["kind"], DAMAGE, data=data)
        anchors[name] = checksum(dest / "index.json")
    save(root / "protocol.json", manifest, True)
    return dict(
        version=VERSION,
        pilot=pilot,
        planned=len(manifest["plan"]),
        cases=len(anchors),
        protocol=checksum(root / "protocol.json"),
        lock=digest(view_lock()),
    )


def opened(root, anchor=None):
    root = safe(root)
    sha = checksum(root / "protocol.json")
    if anchor is not None:
        same(sha, anchor, "contrast protocol anchor")
    doc = load(root / "protocol.json")
    same(doc, protocol(doc["sources"], doc["cases"], doc["pilot"]), "contrast protocol")
    names = {s["case"] for s in doc["plan"]}
    require(
        names == set(doc["cases"]) == {p.name for p in safe(root / "cases").iterdir()}, "contrast case set"
    )
    cases = {}
    for name, sha_case in doc["cases"].items():
        path = root / "cases" / name
        case = open_case(path, sha_case)
        src, kind = name.rsplit("-", 1)
        same(case["spec"], dict(kind=kind, seed=DAMAGE), "contrast event")
        audit = case["data"]["audit"]
        status = validate_source(audit)
        same(
            doc["sources"][src],
            dict(
                split="development" if doc["pilot"] else "heldout",
                family=status["family"],
                semantic=normalized(audit),
                files=status["files"],
                task=case["manifest"]["task"],
                plan=load(path / "index.json")["imported"],
            ),
            "contrast source",
        )
        cases[name] = case
    for src in doc["sources"]:
        require(
            len({digest(cases[src + "-" + k]["clean"]) for k in settings(doc["pilot"])["kinds"]}) == 1,
            "contrast incoming candidate drift",
        )
    return dict(sha=sha, protocol=doc, cases=cases, models={})


def header_fields(case, arm, seed, split):
    require(arm in ("B", "C") and split in ("development", "heldout"), "invalid view assignment")
    base = expectation(case, "B", seed, split, 16)
    return dict(base, arm=arm, variant=VERSION, view_lock=digest(view_lock()))


def ticket(header, score, size, sha):
    return dict(receipt(header, score, size, sha), variant=VERSION, training=False)


def perform(case, out, slot, driver):
    require(type(driver) is FieldModel, "only the locked MLX model can run a contrast")
    header = header_fields(case, slot["arm"], slot["seed"], slot["split"])
    header.update(driver=driver.identity, run_id=uuid4().hex, at=now())
    root = fresh(out)
    desk = Desk(case["facts"], case["draft"], "B")
    view = View(desk, slot["arm"])
    save(root / "header.json", header, True)
    save(root / "initial.json", desk.snapshot(), True)
    events = []
    chain = digest(header)
    cause = None
    remaining = BUDGET["generated"]
    driver.start(slot["seed"])
    with (root / "events.jsonl").open("x", encoding="utf-8") as journal:
        for seq in range(1, 17):
            rounds = 17 - seq
            start = monotonic()
            view.request(events, rounds, remaining)
            try:
                g = driver.generate(view, events, rounds, remaining)
            except Exception as exc:
                cause = "environment"
                save(
                    root / "interruption.json",
                    dict(
                        seq=seq,
                        cause=type(exc).__name__,
                        recent=view.recent,
                        original=view.original,
                        request=view.visible,
                    ),
                    True,
                )
                break
            same(g["request"], view.visible, "contrast actual request")
            e = desk.step(g.pop("raw"), g["stop"], seq)
            remaining -= g["generation_tokens"]
            e.update(
                g, original=view.original, elapsed_ms=round((monotonic() - start) * 1000), previous=chain
            )
            chain = digest(e)
            e["hash"] = chain
            journal.write(canonical(e) + "\n")
            journal.flush()
            os.fsync(journal.fileno())
            events.append(e)
            if desk.submitted or remaining <= 0 or e["stop"] == "timeout":
                break
    state = desk.snapshot()
    reason = close_reason(state, events, BUDGET, cause)
    save(root / "draft.json", state, True)
    if desk.submitted:
        save(root / "submission.json", candidate(case["data"]["task"], state["rows"]), True)
    score = assess(case, state, events, reason)
    save(root / "score.json", score, True)
    save(
        root / "seal.json",
        dict(
            variant=VERSION,
            run_id=header["run_id"],
            events=len(events),
            chain=chain,
            reason=reason,
            files=inventory(root),
        ),
        True,
    )
    return ticket(header, score, len(events), checksum(root / "seal.json"))


def replay(case, root, anchor=None):
    root = safe(root)
    seal = load(root / "seal.json")
    sha = checksum(root / "seal.json")
    if anchor is not None:
        same(sha, anchor, "contrast seal")
    h = load(root / "header.json")
    expected = header_fields(case, h["arm"], h["seed"], h["split"])
    same(h, dict(expected, run_id=h["run_id"], driver=h["driver"], at=h["at"]), "contrast header")
    require(h["driver"]["kind"] == "model" and len(h["run_id"]) == 32, "model only")
    validate_driver(h, root)
    desk = Desk(case["facts"], case["draft"], "B")
    same(load(root / "initial.json"), desk.snapshot(), "initial draft")
    chain = digest(h)
    events = recorded(root)
    remaining = BUDGET["generated"]
    require(len(events) <= 16, "contrast round limit")
    for seq, e in enumerate(events, 1):
        label = f"contrast step {seq}"
        require(
            remaining > 0 and not desk.submitted and (seq == 1 or events[seq - 2]["stop"] != "timeout"),
            "extra step",
        )
        recent, inp, out = e["recent"], e["prompt_tokens"], e["generation_tokens"]
        require(
            integer(recent, 0, 2)
            and integer(inp, h["driver"]["public_prefix_tokens"] + 1)
            and integer(out, 1, min(160, remaining))
            and inp + out <= 4096
            and integer(e["elapsed_ms"])
            and e["stop"] in ("stop", "length", "timeout")
            and type(e["response"]) is str
            and len(e["response"]) <= 65536,
            label + " budget",
        )
        original = desk.request(events[: seq - 1], 17 - seq, remaining, recent)
        actual = render_request(original, h["arm"])
        step = desk.step(e["response"], e["stop"], seq)
        step.update(
            request=actual,
            original=original,
            previous=chain,
            elapsed_ms=e["elapsed_ms"],
            recent=recent,
            prompt_tokens=inp,
            generation_tokens=out,
        )
        chain = digest(step)
        same(e, dict(step, hash=chain), label + " request, action, feedback or chain")
        remaining -= out
    files = {"initial.json", "header.json", "score.json", "draft.json", "events.jsonl"}
    cause = None
    if (root / "interruption.json").exists():
        pause = load(root / "interruption.json")
        require(
            len(events) < 16
            and remaining > 0
            and not desk.submitted
            and integer(pause["recent"], 0, 2)
            and (not events or events[-1]["stop"] != "timeout"),
            "unexpected interruption",
        )
        original = desk.request(events, 16 - len(events), remaining, pause["recent"])
        same(
            pause,
            dict(
                seq=len(events) + 1,
                cause=pause["cause"],
                recent=pause["recent"],
                original=original,
                request=render_request(original, h["arm"]),
            ),
            "interrupted observation",
        )
        cause = "environment"
        files.add("interruption.json")
    state = desk.snapshot()
    same(load(root / "draft.json"), state, "final draft")
    if state["submitted"]:
        same(load(root / "submission.json"), candidate(case["data"]["task"], state["rows"]), "submitted rows")
        files.add("submission.json")
    reason = close_reason(state, events, BUDGET, cause)
    require(reason != "script_end", "truncated contrast")
    score = assess(case, state, events, reason)
    same(load(root / "score.json"), score, "contrast judgement")
    same(
        seal,
        dict(
            variant=VERSION,
            run_id=h["run_id"],
            events=len(events),
            chain=chain,
            reason=reason,
            files=seal["files"],
        ),
        "contrast seal",
    )
    require(set(seal["files"]) == files, "contrast file set")
    check_index(root, seal["files"], {"seal.json"})
    gate = decision(case, score, h, anchor is not None)
    gate["eligible"] = False
    gate["exclusions"].append("contrast")
    return dict(
        receipt=ticket(h, score, len(events), sha),
        score=score,
        gate=gate,
        events=events,
        state=state,
        header=h,
    )


def batch(root, anchor=None, model=None):
    root = safe(root)
    bundle = opened(root, anchor)
    plan = bundle["protocol"]["plan"]
    names = {r["slot"] for r in plan}
    require(
        {p.name for p in safe(root / "runs").iterdir()} <= names
        and {p.name for p in safe(root / "receipts").iterdir()} <= {n + ".json" for n in names},
        "unknown contrast slot",
    )
    driver = None
    seen = set()
    for i, row in enumerate(plan, 1):
        name = row["slot"]
        case = bundle["cases"][row["case"]]
        path = safe(root / "runs" / name)
        receipt_path = safe(root / "receipts" / (name + ".json"))
        if model is not None and not receipt_path.exists():
            if path.exists():
                require((path / "seal.json").is_file(), "interrupted contrast cannot be redrawn")
                rec = replay(case, path)["receipt"]
            else:
                if driver is None:
                    driver = FieldModel(model)
                rec = perform(case, path, row, driver)
            save(receipt_path, rec, True)
            print(
                f"[{i}/{len(plan)}] {name} {rec['steps']} steps {rec['reason']} {rec['hits']}/{rec['targets']} complete={rec['complete']}",
                file=sys.stderr,
                flush=True,
            )
        ticket_data = load(receipt_path)
        r = replay(case, path, ticket_data["seal"])
        same(r["receipt"], ticket_data, "contrast ticket")
        h = r["header"]
        require(
            all(h[k] == row[k] for k in ("arm", "split", "seed")) and h["run_id"] not in seen,
            "contrast run drift",
        )
        seen.add(h["run_id"])
        bundle["models"][name] = r
    return bundle
