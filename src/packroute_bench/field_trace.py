"""Portable, strict field trace. Re-execute every interaction before giving it credit."""

import os
import platform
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
    require,
    safe,
    same,
    save,
)
from .engine import BUDGET, FILES, MODEL, PARAMETERS, REVISION, WEIGHT, Script
from .field_case import FORMAT
from .field_model import FieldModel
from .field_score import assess, decision
from .field_tools import PROMPT, TOOLS, Desk
from .trace import implementation, now, recorded

SPLITS = ("development", "heldout", "unassigned")
CORE = (
    "field_tools.py",
    "field_case.py",
    "field_trace.py",
    "field_model.py",
    "field_score.py",
    "field_batch.py",
    "field_policy.py",
    "sample-files.json",
    "field_prompt.txt",
)


def lock():
    return dict(
        version=FORMAT,
        model=MODEL,
        revision=REVISION,
        weights=WEIGHT,
        files=FILES,
        engine="mlx-lm 0.32.2",
        decode=PARAMETERS,
        budget=BUDGET,
        prompt=digest(PROMPT),
        tools=list(TOOLS),
        implementation={**implementation(), **{n: checksum(Path(__file__).with_name(n)) for n in CORE}},
    )


def expectation(case, arm, seed, split, rounds):
    require(
        arm in ("A", "B") and integer(seed, 0, 2**32 - 1) and split in SPLITS and integer(rounds, 1, 16),
        "invalid arm, seed, split or round budget",
    )
    return dict(
        version=FORMAT,
        case=case["manifest"]["id"],
        task_id=case["manifest"]["task"],
        family=case["manifest"]["family"],
        start_state=case["manifest"]["draft"],
        lock=digest(lock()),
        arm=arm,
        seed=seed,
        split=split,
        budget=dict(BUDGET, rounds=rounds),
    )


def close_reason(state, events, budget, interrupted=None):
    if state["submitted"]:
        return "submitted"
    if interrupted == "environment":
        return interrupted
    if events and events[-1]["stop"] == "timeout":
        return "timeout"
    if sum(e["generation_tokens"] for e in events) >= budget["generated"]:
        return "generation_limit"
    if len(events) >= budget["rounds"]:
        return "round_limit"
    return "script_end"


def receipt(header, verdict, count, seal):
    return dict(
        version=FORMAT,
        case=header["case"],
        run_id=header["run_id"],
        driver=header["driver"]["kind"],
        arm=header["arm"],
        seed=header["seed"],
        steps=count,
        complete=verdict["complete"],
        hits=verdict["hits"],
        targets=verdict["targets"],
        reason=verdict["reason"],
        seal=seal,
    )


def run(case, out, driver, arm="A", seed=17, split="unassigned", rounds=16):
    require(type(driver) in (FieldModel, Script), "unknown driver")
    header = expectation(case, arm, seed, split, rounds)
    header.update(
        run_id=uuid4().hex,
        at=now(),
        driver=driver.identity,
        host=dict(os=platform.system(), cpu=platform.machine(), python=platform.python_version()),
    )
    root = fresh(out)
    w = Desk(case["facts"], case["draft"], arm)
    save(root / "header.json", header, True)
    save(root / "initial.json", w.snapshot(), True)
    if type(driver) is Script:
        save(root / "script.json", driver.actions, True)
    chain = digest(header)
    events = []
    remaining = BUDGET["generated"]
    interrupted = None
    driver.start(seed)
    with (root / "events.jsonl").open("x", encoding="utf8") as journal:
        for seq in range(1, rounds + 1):
            t = monotonic()
            try:
                g = driver.generate(w, events, rounds - seq + 1, remaining)
            except Exception as exc:
                interrupted = "environment"
                save(
                    root / "interruption.json",
                    dict(
                        seq=seq,
                        kind=interrupted,
                        cause=type(exc).__name__,
                        request=w.request(events, rounds - seq + 1, remaining),
                    ),
                    True,
                )
                break
            if g is None:
                break
            e = w.step(g.pop("raw"), g["stop"], seq)
            remaining -= g["generation_tokens"]
            e.update(g, elapsed_ms=round((monotonic() - t) * 1000), previous=chain)
            chain = digest(e)
            e["hash"] = chain
            journal.write(canonical(e) + "\n")
            journal.flush()
            os.fsync(journal.fileno())
            events.append(e)
            if w.submitted or remaining <= 0 or e["stop"] == "timeout":
                break
    state = w.snapshot()
    reason = close_reason(state, events, header["budget"], interrupted)
    save(root / "draft.json", state, True)
    if state["submitted"]:
        save(root / "submission.json", candidate(case["data"]["task"], state["rows"]), True)
    try:
        score = assess(case, state, events, reason)
    except Exception as exc:
        save(root / "scorer-fault.json", dict(seq=len(events), cause=type(exc).__name__), True)
        raise Fault("field assessment failed; original files retained", "scorer") from exc
    save(root / "score.json", score, True)
    terminal = dict(
        version=FORMAT,
        run_id=header["run_id"],
        events=len(events),
        final=digest(state),
        chain=chain,
        reason=reason,
        files=inventory(root),
    )
    save(root / "seal.json", terminal, True)
    return receipt(header, score, len(events), checksum(root / "seal.json"))


def validate_driver(header, root):
    d = header["driver"]
    if d["kind"] == "script":
        script = Script(load(root / "script.json"))
        same(d, script.identity, "script identity")
        return script
    require(d["kind"] == "model" and not (root / "script.json").exists(), "unexpected driver")
    for k, v in dict(
        name=MODEL, revision=REVISION, weights=WEIGHT, files=digest(FILES), decoding=PARAMETERS
    ).items():
        same(d[k], v, "model." + k)
    require(
        d["engine"]["mlx-lm"] == "0.32.2" and integer(d["public_prefix_tokens"], 1, 4096),
        "unexpected model metadata",
    )
    return None


def replay(case, root, anchor=None):
    root = safe(root)
    seal = load(root / "seal.json")
    if anchor is not None:
        same(checksum(root / "seal.json"), anchor, "external run anchor")
    h = load(root / "header.json")
    rounds = h["budget"]["rounds"]
    for k, v in expectation(case, h["arm"], h["seed"], h["split"], rounds).items():
        same(h[k], v, f"header.{k}")
    script = validate_driver(h, root)
    w = Desk(case["facts"], case["draft"], h["arm"])
    same(load(root / "initial.json"), w.snapshot(), "initial snapshot")
    chain = digest(h)
    remaining = BUDGET["generated"]
    events = recorded(root)
    require(len(events) <= rounds, "too many actions")
    for seq, ent in enumerate(events, 1):
        label = f"events.jsonl #{seq}"
        require(
            not w.submitted and remaining > 0 and (seq == 1 or events[seq - 2]["stop"] != "timeout"),
            label + " after close",
        )
        event = dict(ent)
        sha = event.pop("hash")
        same(sha, digest(event), label + " hash")
        same(event["previous"], chain, label + " chain")
        chain = sha
        recent = event["recent"]
        require(integer(recent, 0, 2), label + " history")
        req = w.request(events[: seq - 1], rounds - seq + 1, remaining, recent)
        same(event["request"], req, label + " request")
        inp, out = event["prompt_tokens"], event["generation_tokens"]
        require(
            integer(inp)
            and integer(out, 0, min(remaining, 160))
            and inp + out <= 4096
            and integer(event["elapsed_ms"]),
            label + " budget",
        )
        raw, stop = event["response"], event["stop"]
        require(
            type(raw) is str and len(raw) <= 65536 and stop in ("stop", "length", "timeout"),
            label + " response",
        )
        if script:
            g = script.generate(w, events[: seq - 1], rounds - seq + 1, remaining)
            same(
                g,
                dict(
                    request=req, recent=recent, raw=raw, stop=stop, prompt_tokens=inp, generation_tokens=out
                ),
                label + " script",
            )
        else:
            require(inp > h["driver"]["public_prefix_tokens"] and out >= 1, label + " model usage")
        remaining -= out
        replayed = w.step(raw, stop, seq)
        for k, v in replayed.items():
            same(event[k], v, label + " " + k)
    state = w.snapshot()
    cause = None
    names = {"events.jsonl", "header.json", "initial.json", "score.json", "draft.json"}
    if script:
        names.add("script.json")
    if state["submitted"]:
        names.add("submission.json")
    if (root / "interruption.json").exists():
        names.add("interruption.json")
        stop = load(root / "interruption.json")
        require(
            stop["seq"] == len(events) + 1 and stop["kind"] == "environment" and not state["submitted"],
            "invalid interruption",
        )
        same(stop["request"], w.request(events, rounds - len(events), remaining), "interruption request")
        cause = "environment"
    reason = close_reason(state, events, h["budget"], cause)
    require(reason != "script_end" or (script and len(script.actions) == len(events)), "truncated trace")
    expected = dict(
        version=FORMAT,
        run_id=h["run_id"],
        events=len(events),
        final=digest(state),
        chain=chain,
        reason=reason,
    )
    same({k: v for k, v in seal.items() if k != "files"}, expected, "run close")
    same(sorted(seal["files"]), sorted(names), "sealed file set")
    same(load(root / "draft.json"), state, "draft.json")
    if state["submitted"]:
        same(
            load(root / "submission.json"), candidate(case["data"]["task"], state["rows"]), "submission.json"
        )
    verdict = assess(case, state, events, reason)
    same(load(root / "score.json"), verdict, "score.json")
    check_index(root, seal["files"], {"seal.json"})
    gate = decision(case, verdict, h, anchor is not None)
    return dict(
        receipt=receipt(h, verdict, len(events), checksum(root / "seal.json")),
        gate=gate,
        score=verdict,
        header=h,
        events=events,
        state=state,
    )
