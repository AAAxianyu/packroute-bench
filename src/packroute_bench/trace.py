"""Append-only observations, closure, offline tool replay, and guarded exports."""

import platform
import re
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from uuid import uuid4

from .bundle import candidate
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
    read,
    require,
    safe,
    same,
    save,
)
from .engine import BUDGET, FILES, MODEL, PARAMETERS, REVISION, WEIGHT, LocalModel, Script
from .judge import evaluate
from .workspace import PROMPT, Workspace

IMPLEMENTATION = (
    "materials.py",
    "planning.py",
    "bundle.py",
    "judge.py",
    "engine.py",
    "workspace.py",
    "trace.py",
    "common.py",
    "prompt.txt",
    "model-files.json",
)


def implementation():
    return {name: checksum(Path(__file__).with_name(name)) for name in IMPLEMENTATION}


def now():
    return datetime.now(timezone.utc).isoformat()


def verdict(data, w, reason):
    submitted = w.state["submitted"]
    artifact = candidate(data["task"], w.state["draft"])
    result = evaluate(data["task"], data["audit"], artifact, submitted, w.actions)
    if not submitted and not any(type(k) is tuple for k in w.actions):
        result["level"] = "failed"
    if reason in ("environment", "scorer"):
        result.update(level="unassessable", passed=0, cause=reason)
    result["end_reason"] = reason
    if not submitted and reason not in ("environment", "scorer"):
        result["cause"] = reason
    if submitted:
        artifact["impact"] = result["impact"]
        result["candidate_hash"] = digest(artifact)
    return artifact, result


def finish(reason, w, events, budget):
    if w.state["submitted"]:
        return "submitted"
    if reason in {"environment", "scorer", "timeout"}:
        return reason
    if sum(e["generation_tokens"] for e in events) >= budget["generated"]:
        return "generation_limit"
    if len(events) >= budget["rounds"]:
        return "round_limit"
    return "script_end"


def run(data, root, driver, group="A", seed=17, rounds=16):
    require(
        group in ("A", "B") and integer(seed, 0, 2**32 - 1) and integer(rounds, 1, 16),
        "invalid group/seed/rounds",
    )
    require(type(driver) in (Script, LocalModel), "unsupported execution driver")
    root = fresh(root)
    task = data["task"]
    w = Workspace(data, group)
    budget = dict(BUDGET, rounds=rounds)
    header = dict(
        version=1,
        run_id=uuid4().hex,
        start=now(),
        task_id=task["id"],
        scenario=task["scenario"],
        family=task["family"],
        initial=task["initial"],
        contract=task["contract"],
        group=group,
        seed=seed,
        implementation=implementation(),
        driver=driver.identity,
        budget=budget,
        prompt_hash=digest(PROMPT),
        platform=dict(os=platform.system(), arch=platform.machine(), python=platform.python_version()),
    )
    save(root / "header.json", header, True)
    save(root / "initial.json", data["initial"], True)
    chain = digest(header)
    events, used = [], 0
    start = monotonic()
    driver.start(seed)
    reason = None
    with (root / "events.jsonl").open("x", encoding="utf-8") as stream:
        for number in range(1, rounds + 1):
            t = monotonic()
            try:
                response = driver.generate(w, events, rounds - number + 1, budget["generated"] - used)
            except Exception as exc:
                reason = "environment"
                save(root / "fault.json", dict(kind=reason, seq=number, exception=type(exc).__name__))
                break
            if response is None:
                break
            used += response["generation_tokens"]
            event = w.step(response.pop("raw"), number, response["stop"])
            event.update(response, previous=chain, elapsed_ms=round(1000 * (monotonic() - t)))
            chain = digest(event)
            event["hash"] = chain
            stream.write(canonical(event) + "\n")
            stream.flush()
            events.append(event)
            if w.state["submitted"] or used >= budget["generated"]:
                break
            if response["stop"] == "timeout" or monotonic() - start >= budget["soft_seconds"]:
                reason = "timeout"
                break
    reason = finish(reason, w, events, budget)
    save(root / "draft.json", w.state, True)
    try:
        artifact, result = verdict(data, w, reason)
    except Exception as exc:
        save(root / "scorer-fault.json", dict(kind="scorer", seq=len(events), exception=type(exc).__name__))
        raise Fault(f"scorer failed after action {len(events)}: {type(exc).__name__}", "scorer") from exc
    if w.state["submitted"]:
        save(root / "submission.json", artifact, True)
    save(root / "verdict.json", result, True)
    seal = dict(
        version=1,
        run_id=header["run_id"],
        final=digest(w.state),
        chain=chain,
        events=len(events),
        reason=reason,
        files=inventory(root),
        duration_ms=round((monotonic() - start) * 1000),
    )
    save(root / "seal.json", seal, True)
    return dict(
        version=1,
        run_id=header["run_id"],
        seal=checksum(root / "seal.json"),
        reason=reason,
        level=result["level"],
        passed=result["passed"],
        events=len(events),
        violations=result["violations"],
    )


def recorded(root):
    return [loads(line) for line in read(root / "events.jsonl").decode("utf-8").splitlines()]


def validate_header(header, data):
    task = data["task"]
    require(type(header.get("version")) is int and header["version"] == 1, "unsupported run format")
    for k in ("scenario", "family", "initial", "contract"):
        same(header[k], task[k], f"header.{k}")
    same(header["task_id"], task["id"], "header.task_id")
    same(header["implementation"], implementation(), "tool implementation")
    same(header["prompt_hash"], digest(PROMPT), "prompt")
    require(header["group"] in ("A", "B") and integer(header["seed"], 0, 2**32 - 1), "invalid group or seed")
    budget = header["budget"]
    require(integer(budget["rounds"], 1, 16), "invalid rounds")
    same(budget, dict(BUDGET, rounds=budget["rounds"]), "budget")
    driver = header["driver"]
    if driver["kind"] == "model":
        for k, v in dict(
            name=MODEL, revision=REVISION, weights=WEIGHT, files=digest(FILES), decoding=PARAMETERS
        ).items():
            same(driver[k], v, "model." + k)
        require(
            driver["engine"]["mlx-lm"] == "0.32.2" and integer(driver["public_prefix_tokens"], 1, 4096),
            "unrecognized engine or prefix",
        )
    else:
        require(driver["kind"] == "script" and "script_hash" in driver, "unsupported driver")


def replay(data, root, anchor=None):
    root = safe(root)
    seal = load(root / "seal.json")
    if anchor is not None:
        same(checksum(root / "seal.json"), anchor, "seal.json external anchor")
    h = load(root / "header.json")
    validate_header(h, data)
    same(load(root / "initial.json"), data["initial"], "initial state")
    w = Workspace(data, h["group"])
    budget, chain, used = h["budget"], digest(h), 0
    events = recorded(root)
    require(len(events) <= budget["rounds"], "events.jsonl exceeds budget")
    for seq, entry in enumerate(events, 1):
        where = f"events.jsonl action {seq}"
        require(not w.state["submitted"] and used < budget["generated"], f"{where} after termination")
        event = entry.copy()
        actual = event.pop("hash")
        same(actual, digest(event), f"{where} hash")
        same(event["previous"], chain, f"{where} previous")
        chain = actual
        recent = event["recent"]
        require(integer(recent, 0, 2), f"{where} history bound")
        req = w.request(events[: seq - 1], budget["rounds"] - seq + 1, budget["generated"] - used, recent)
        same(event["request"], req, f"{where} request")
        inp, out = event["prompt_tokens"], event["generation_tokens"]
        require(
            integer(inp)
            and integer(out, 0, budget["response"])
            and integer(event["elapsed_ms"])
            and inp + out <= budget["context"]
            and used + out <= budget["generated"],
            f"{where} token budget",
        )
        is_model = h["driver"]["kind"] == "model"
        require(
            (inp >= h["driver"]["public_prefix_tokens"] and out >= 1) if is_model else (inp == out == 0),
            f"{where} source/usage mismatch",
        )
        used += out
        require(event["stop"] in ("length", "stop", "timeout"), f"{where} stop")
        require(
            type(event["response"]) is str and len(event["response"]) <= 65536, f"{where} invalid response"
        )
        reconstructed = w.step(event["response"], seq, event["stop"])
        for field, expected in reconstructed.items():
            same(event[field], expected, f"{where} {field}")
    same(seal["version"], 1, "seal.version")
    same(seal["run_id"], h["run_id"], "run_id")
    same(seal["chain"], chain, "final chain")
    same(seal["events"], len(events), "event count")
    same(seal["final"], digest(w.state), "final state")
    reason = finish(seal["reason"], w, events, budget)
    same(seal["reason"], reason, "reason")
    require(reason != "script_end" or h["driver"]["kind"] == "script", "unexpected model truncation")
    require(
        reason != "environment" or load(root / "fault.json")["kind"] == reason, "missing environment fault"
    )
    same(load(root / "draft.json"), w.state, "draft.json")
    artifact, result = verdict(data, w, reason)
    if w.state["submitted"]:
        same(load(root / "submission.json"), artifact, "submission.json")
    else:
        require(not (root / "submission.json").exists(), "unexpected submission.json")
    same(load(root / "verdict.json"), result, "verdict.json rescore")
    check_index(root, seal["files"], {"seal.json"})
    source = data["audit"]["source"]
    result.update(
        trajectory_verified=True,
        anchored=anchor is not None,
        replayed=len(events),
        run_id=h["run_id"],
        export_eligible=bool(
            anchor
            and source["public"]
            and source["license"] == "CC BY 4.0"
            and h["driver"]["kind"] == "model"
            and result["passed"]
        ),
    )
    return result


def export_record(data, root, result, events, h):
    if not result["export_eligible"] and result["passed"]:
        return "excluded", None
    source = data["audit"]["source"]
    if not source["public"] or source["license"] != "CC BY 4.0" or h["driver"]["kind"] != "model":
        return "excluded", None
    record = dict(
        version=1,
        task_id=h["task_id"],
        run_id=h["run_id"],
        family=h["family"],
        source=source,
        model=h["driver"],
        group=h["group"],
        seed=h["seed"],
        interactions=[
            dict(
                request=e["request"],
                response=e["response"],
                feedback=e["feedback"],
                action=e["action"],
                seq=e["seq"],
            )
            for e in events
        ],
        artifact=load(root / "submission.json") if result["submitted"] else load(root / "draft.json"),
        verdict=result,
        seal=checksum(root / "seal.json"),
    )
    sensitive = r"(?i)/(?:users|home|private|tmp|var)/|[A-Za-z]:\\\\|(?:api[_-]?key|password|secret|bearer)\s*[=: ]|sk-[a-z0-9]{16,}"
    require(not re.search(sensitive, canonical(record)), "sensitive content detected, review locally")
    return ("positive" if result["export_eligible"] else "failure"), record


def export(data, root, out, anchor):
    root = safe(root)
    result = replay(data, root, anchor)
    group, record = export_record(data, root, result, recorded(root), load(root / "header.json"))
    require(
        record is not None, "export excluded: check source license, model origin and independent seal anchor"
    )
    dest = fresh(out)
    save(dest / f"{group}.jsonl", record)
    return dict(version=1, group=group, count=1, digest=digest(record))
