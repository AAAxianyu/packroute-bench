"""Source-isolated matrix. Only explicitly sealed attempts may be skipped on resume."""

import re
import sys
from pathlib import Path

from .bundle import open_task
from .common import (
    checksum,
    digest,
    fresh,
    integer,
    load,
    require,
    safe,
    same,
    save,
)
from .engine import BUDGET, Script
from .field_case import FORMAT, KINDS, create, open_case, positive_actions
from .field_model import FieldModel
from .field_policy import validate_source
from .field_trace import SPLITS, lock, replay, run

SEEDS = (17, 41)
INJECTION_SEED = 17
CONTROLS = ("blind", "transfer", "reachable")


def valid_name(name):
    require(type(name) is str and re.fullmatch("[a-z][a-z0-9-]{0,31}", name), "invalid source name")
    return name


def normalized(audit):
    return digest(audit["tables"])


def member(root, rel):
    require(
        type(rel) is str and rel and not Path(rel).is_absolute() and "\\" not in rel,
        "expected a relative path",
    )
    return safe(root / rel)


def contract(sources, cases):
    plan = []
    for name, source in sources.items():
        valid_name(name)
        for kind in KINDS:
            case = f"{name}-{kind}"
            for seed in SEEDS:
                for arm in ("A", "B"):
                    plan.append(
                        dict(
                            slot=f"{case}-{arm}-{seed}",
                            case=case,
                            source=name,
                            split=source["split"],
                            arm=arm,
                            seed=seed,
                            kind=kind,
                        )
                    )
    return dict(
        version=FORMAT,
        experiment="single-row-feedback-v1",
        lock=lock(),
        cases=cases,
        sources=sources,
        seeds=list(SEEDS),
        injection_seed=INJECTION_SEED,
        controls=list(CONTROLS),
        retries=0,
        intervention="same mismatch locations and inspection values: A shared column header, B named fields",
        delivery="verified check, inspect current key after latest edit, target-only edits, clear recheck, submit",
        plan=sorted(plan, key=lambda s: (s["source"], KINDS.index(s["kind"]), s["seed"], s["arm"])),
    )


def assert_separate(sources):
    seen = {}
    for name, s in sources.items():
        valid_name(name)
        require(s["split"] in SPLITS[:2], "split must be development or heldout")
        for field in ("family", "semantic", "files", "task"):
            k = (field, s[field])
            if k in seen:
                require(
                    seen[k]["split"] == s["split"],
                    f"{name}: source leakage across splits ({field})",
                    "materials",
                )
                require(field == "family", f"{name}: duplicate or aliased source ({field})", "materials")
            seen[k] = s


def config(path):
    path = safe(path)
    suite = load(path)
    require(
        type(suite) is dict
        and set(suite) == {"version", "sources"}
        and integer(suite["version"], 1, 1)
        and type(suite["sources"]) is list
        and 1 <= len(suite["sources"]) <= 24,
        "invalid suite descriptor",
    )
    sources = {}
    loaded = {}
    for s in suite["sources"]:
        require(
            type(s) is dict and set(s) in ({"name", "task", "split"}, {"name", "task", "plan", "split"}),
            "bad source fields",
        )
        name = valid_name(s["name"])
        require(name not in sources, "duplicate source name")
        root = member(path.parent, s["task"])
        plan = member(path.parent, s["plan"]) if "plan" in s else None
        data = open_task(root)
        audit = data["audit"]
        status = validate_source(audit)
        sources[name] = dict(
            split=s["split"],
            family=status["family"],
            semantic=normalized(audit),
            files=status["files"],
            task=data["task"]["id"],
            plan=checksum(plan) if plan else None,
        )
        loaded[name] = (root, plan, data)
    assert_separate(sources)
    return sources, loaded


def control_actions(cases, name):
    case = cases[name]
    duration = name.rsplit("-", 1)[0] + "-duration"
    return dict(
        blind=[{"tool": "check"}, {"tool": "submit"}],
        transfer=positive_actions(cases[duration]),
        reachable=positive_actions(case),
    )


def prepare(path, out):
    sources, loaded = config(path)
    root = fresh(out)
    for folder in ("cases", "runs", "receipts", "controls"):
        fresh(root / folder)
    cases = {}
    anchors = {}
    for name, (task, plan, data) in loaded.items():
        for kind in KINDS:
            case = name + "-" + kind
            target = root / "cases" / case
            cases[case] = create(task, target, plan, kind, INJECTION_SEED, data=data)
            anchors[case] = checksum(target / "index.json")
    protocol = contract(sources, anchors)
    save(root / "protocol.json", protocol, True)
    receipts = {}
    for case, data in cases.items():
        for title, actions in control_actions(cases, case).items():
            slot = case + "-" + title
            path = root / "controls" / slot
            rec = run(data, path, Script(actions))
            result = replay(data, path, rec["seal"])
            same(rec, result["receipt"], slot + " control receipt")
            if title == "reachable":
                require(rec["complete"], slot + " control failed", "scorer")
            receipts[slot] = rec
    save(root / "control-index.json", receipts, True)
    return dict(
        version=FORMAT,
        cases=len(cases),
        planned=len(protocol["plan"]),
        controls=len(receipts),
        protocol=checksum(root / "protocol.json"),
        control_index=checksum(root / "control-index.json"),
        lock=digest(protocol["lock"]),
    )


def opened(root, controls=True):
    root = safe(root)
    s = load(root / "protocol.json")
    assert_separate(s["sources"])
    same(s, contract(s["sources"], s["cases"]), "field protocol")
    expected = {r["case"] for r in s["plan"]}
    require(
        expected and expected == set(s["cases"]) == {p.name for p in (root / "cases").iterdir()},
        "case set drift",
    )
    cases = {}
    for name, anchor in s["cases"].items():
        case_root = root / "cases" / name
        case = open_case(case_root, anchor)
        src, kind = name.rsplit("-", 1)
        same(case["spec"], dict(kind=kind, seed=INJECTION_SEED), name + " spec")
        data = case["data"]
        source = data["audit"]
        status = validate_source(source)
        source_entry = dict(
            split=s["sources"][src]["split"],
            family=status["family"],
            semantic=normalized(source),
            files=status["files"],
            task=data["task"]["id"],
            plan=load(case_root / "index.json")["imported"],
        )
        same(s["sources"][src], source_entry, name + " source")
        cases[name] = case
    for source in s["sources"]:
        require(
            len({digest(cases[source + "-" + k]["clean"]) for k in KINDS}) == 1, "different incoming plans"
        )
    control_results = {}
    if controls:
        receipts = load(root / "control-index.json")
        for name, case in cases.items():
            for title, actions in control_actions(cases, name).items():
                slot = name + "-" + title
                path = root / "controls" / slot
                same(load(path / "script.json"), actions, slot + " control actions")
                result = replay(case, path, receipts[slot]["seal"])
                same(receipts[slot], result["receipt"], slot + " control")
                require(title != "reachable" or result["score"]["complete"], "reference proof failed")
                control_results[slot] = result
        same(sorted(receipts), sorted(control_results), "control index")
        same(sorted(p.name for p in (root / "controls").iterdir()), sorted(receipts), "control folders")
    return s, cases, control_results


def verify_slot(root, cases, slot):
    name = slot["slot"]
    path = root / "runs" / name
    receipt = load(root / "receipts" / (name + ".json"))
    result = replay(cases[slot["case"]], path, receipt["seal"])
    same(result["receipt"], receipt, name + " receipt")
    h = result["header"]
    require(
        h["driver"]["kind"] == "model"
        and h["split"] == slot["split"]
        and h["seed"] == slot["seed"]
        and h["arm"] == slot["arm"]
        and h["budget"] == BUDGET,
        name + " not an authorized model attempt",
    )
    return result


def execute(root, model, anchor=None):
    root = safe(root)
    if anchor:
        same(checksum(root / "protocol.json"), anchor, "protocol anchor")
    protocol, cases, _ = opened(root)
    driver = None
    for i, slot in enumerate(protocol["plan"], 1):
        name = slot["slot"]
        dest = safe(root / "runs" / name)
        ticket = safe(root / "receipts" / (name + ".json"))
        if ticket.exists():
            verify_slot(root, cases, slot)
            continue
        if dest.exists():
            require((dest / "seal.json").is_file(), f"{name}: unsealed interruption, no resampling allowed")
            rec = replay(cases[slot["case"]], dest)["receipt"]
        else:
            if driver is None:
                driver = FieldModel(model)
            rec = run(cases[slot["case"]], dest, driver, slot["arm"], slot["seed"], slot["split"])
        save(ticket, rec, True)
        verify_slot(root, cases, slot)
        print(
            f"[{i}/{len(protocol['plan'])}] {name} {rec['steps']} steps {rec['reason']} "
            f"{rec['hits']}/{rec['targets']} complete={rec['complete']}",
            file=sys.stderr,
            flush=True,
        )
    return dict(version=FORMAT, total=len(protocol["plan"]), protocol=checksum(root / "protocol.json"))
