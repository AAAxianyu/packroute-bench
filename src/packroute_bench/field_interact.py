"""Untrusted, local JSONL client. Public observations out, text actions in, no plugin execution."""

import os
import sys

from .common import (
    canonical,
    check_index,
    checksum,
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
from .engine import BUDGET, Script
from .field_case import open_case
from .field_tools import Desk
from .field_trace import replay, run

ORIGIN = "external-unverified"
LIMIT = 65536


def observation(messages, seq):
    return dict(type="observation", origin=ORIGIN, seq=seq, messages=messages)


def interaction(case_root, out, arm="B", rounds=16, policy=None):
    require(integer(rounds, 1, 16), "external rounds must be 1–16")
    case = open_case(case_root)
    root = fresh(out)
    w = Desk(case["facts"], case["draft"], arm)
    actions, history = [], []
    ended = False
    with (root / "exchange.jsonl").open("x", encoding="utf8") as journal:

        def record(item):
            journal.write(canonical(item) + "\n")
            journal.flush()
            os.fsync(journal.fileno())

        for seq in range(1, rounds + 1):
            request = observation(w.request(history, rounds - seq + 1, BUDGET["generated"]), seq)
            record(request)
            if policy is None:
                print(canonical(request), flush=True)
                line = sys.stdin.readline(LIMIT + 2)
            else:
                line = canonical(policy.choose(request["messages"]))
            if line == "":
                ended = True
                break
            raw = line.removesuffix("\n").removesuffix("\r")
            require(len(raw) <= LIMIT, "action exceeds JSONL transport bound")
            actions.append(raw)
            record(dict(type="action", seq=seq, raw=raw))
            step = w.step(raw[:2048], "length" if len(raw) > 2048 else "stop", seq)
            history.append(step)
            if w.submitted:
                break
    require(actions, "external client closed before first action")
    rec = run(case, root / "run", Script(actions), arm=arm, rounds=rounds)
    save(
        root / "external.json",
        dict(
            version=1,
            origin=ORIGIN,
            training=False,
            receipt=rec,
            eof=ended,
            exchange=checksum(root / "exchange.jsonl"),
        ),
        True,
    )
    save(root / "index.json", inventory(root), True)
    return verify(case_root, root, checksum(root / "index.json"))


def verify(case_root, path, anchor=None):
    case = open_case(case_root)
    root = safe(path)
    sha = checksum(root / "index.json")
    if anchor is not None:
        same(sha, anchor, "external exchange anchor")
    index = load(root / "index.json")
    check_index(root, index, {"index.json"})
    info = load(root / "external.json")
    result = replay(case, root / "run", info["receipt"]["seal"])
    rec = result["receipt"]
    h = result["header"]
    require(
        rec["driver"] == "script" and h["split"] == "unassigned" and not result["gate"]["eligible"],
        "only unassigned scripts are permitted",
    )
    same(
        info,
        dict(
            version=1,
            origin=ORIGIN,
            training=False,
            receipt=rec,
            eof=info["eof"],
            exchange=checksum(root / "exchange.jsonl"),
        ),
        "external session",
    )
    require(type(info["eof"]) is bool, "invalid terminal state")
    same(
        sorted(index),
        sorted(["exchange.jsonl", "external.json", *["run/" + k for k in inventory(root / "run")]]),
        "external file set",
    )
    actions = load(root / "run/script.json")
    events = result["events"]
    require(
        len(actions) == len(events) and all(type(x) is str and len(x) <= LIMIT for x in actions),
        "external actions must be bounded raw lines",
    )
    trace = [loads(line) for line in read(root / "exchange.jsonl").decode("utf-8").split("\n") if line]
    require(len(trace) == 2 * len(events) + int(info["eof"]), "external transcript length")
    w = Desk(case["facts"], case["draft"], h["arm"])
    for i, e in enumerate(events):
        same(trace[2 * i], observation(e["request"], i + 1), "external observation")
        same(trace[2 * i + 1], dict(type="action", seq=i + 1, raw=actions[i]), "external input")
        live = w.step(actions[i][:2048], "length" if len(actions[i]) > 2048 else "stop", i + 1)
        same(live, {k: e[k] for k in live}, "external feedback")
    same(info["eof"], not w.submitted and len(events) < h["budget"]["rounds"], "external EOF")
    if info["eof"]:
        msg = w.request(events, h["budget"]["rounds"] - len(events), BUDGET["generated"])
        same(trace[-1], observation(msg, len(events) + 1), "final observation before EOF")
    s = result["score"]
    return dict(
        type="terminal",
        origin=ORIGIN,
        training=False,
        driver="script",
        verified=True,
        anchor=sha,
        seal=rec["seal"],
        steps=len(events),
        reason=rec["reason"],
        feasible=s["feasible"],
        complete=s["complete"],
        hits=s["hits"],
        targets=s["targets"],
        invalid=s["invalid"],
    )
