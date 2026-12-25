"""Pre-register the matrix, calibrate every task, then append one attempt per planned cell."""

import sys
from time import monotonic

from .bundle import SCENARIOS, build, open_task
from .common import checksum, digest, fresh, load, require, safe, same, save
from .engine import BUDGET, FILES, MODEL, PARAMETERS, REVISION, WEIGHT, LocalModel
from .trace import implementation, replay, run
from .workspace import PROMPT

SHOPS = ("tarigan", "odd", "even", "first20", "last20", "lake")
SEEDS = (17, 41, 83)


def plan(quick=False):
    slots = []
    for shop in SHOPS:
        for scene in SCENARIOS:
            task = shop + "-" + scene
            for attempt, seed in enumerate(SEEDS, 1):
                for group in ("A", "B"):
                    is_quick = shop == SHOPS[0] and attempt <= 2
                    if not quick or is_quick:
                        slots.append(
                            dict(
                                slot=f"{task}-{group}-{seed}",
                                task=task,
                                shop=shop,
                                scenario=scene,
                                group=group,
                                attempt=attempt,
                                seed=seed,
                                quick=is_quick,
                            )
                        )
    return sorted(slots, key=lambda s: not s["quick"])


def protocol(tasks, quick):
    return dict(
        version=1,
        experiment="packroute-paired-1",
        quick_only=quick,
        plan=plan(quick),
        model=MODEL,
        revision=REVISION,
        weights=WEIGHT,
        model_files=FILES,
        engine="mlx-lm 0.32.2",
        implementation=implementation(),
        prompt_hash=digest(PROMPT),
        decoding=PARAMETERS,
        budget=BUDGET,
        intervention="B adds up to three step_diagnostics and three late_ticks_by_order entries",
        history="current and 2 recent actions plus last output, then 1 or 0 if context overflows",
        cache="per-call copy of exact public token prefix only; full context accounting",
        retries=0,
        tasks={k: d["task"]["id"] for k, d in tasks.items()},
    )


def prepare(examples, root, quick=False):
    root = fresh(root)
    tasks = {}
    for s in plan(quick):
        if s["task"] not in tasks:
            tasks[s["task"]] = build(safe(examples) / s["shop"], root / "tasks" / s["task"], s["scenario"])
    contract = protocol(tasks, quick)
    save(root / "protocol.json", contract, True)
    fresh(root / "runs")
    fresh(root / "receipts")
    return dict(
        protocol=checksum(root / "protocol.json"),
        prompt=digest(PROMPT),
        implementation=digest(implementation()),
        tasks=len(tasks),
        planned=len(contract["plan"]),
    )


def read_tasks(root):
    contract = load(root / "protocol.json")
    quick = contract["quick_only"]
    same(contract["plan"], plan(quick), "fixed plan")
    tasks = {s["task"]: None for s in plan(quick)}
    for task in tasks:
        tasks[task] = open_task(root / "tasks" / task, contract["tasks"][task])
    same(contract, protocol(tasks, quick), "protocol.json")
    return contract, tasks


def execute_plan(root, model):
    root = safe(root)
    contract, tasks = read_tasks(root)
    driver = LocalModel(model)
    for n, cell in enumerate(contract["plan"], 1):
        name = cell["slot"]
        receipt = safe(root / "receipts" / (name + ".json"))
        data = tasks[cell["task"]]
        dest = root / "runs" / name
        if receipt.exists():
            replay(data, dest, load(receipt)["seal"])
            continue
        require(not safe(dest).exists(), f"{name} already started, do not overwrite or retry")
        result = run(data, dest, driver, cell["group"], cell["seed"])
        t = monotonic()
        verified = replay(data, dest, result["seal"])
        elapsed = round((monotonic() - t) * 1000000)
        same(verified["passed"], result["passed"], "replay result")
        save(receipt, dict(cell=cell, replay_us=elapsed, **result), True)
        print(
            f"[{n}/{len(contract['plan'])}] {name} {result['events']} {result['reason']} {result['level']}",
            file=sys.stderr,
            flush=True,
        )
    return len(contract["plan"])
