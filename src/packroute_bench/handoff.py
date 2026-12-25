"""Sequential business handoff, segregated from the paired benchmark."""

from .bundle import SCENARIOS, build, candidate, describe, open_task
from .common import digest, fresh, load, require, safe, same, save
from .engine import LocalModel
from .judge import evaluate
from .planning import DAY, arrange, change, expand
from .trace import replay, run


def next_stage(previous, artifact, anchor, scene):
    """Build from the exact prior submission, never from an independent post-event reference."""
    audit = previous["audit"]
    parent = previous["task"]
    before = evaluate(parent, audit, artifact)
    require(
        before["feasible"] and parent["scenario"] == ("base" if scene == "outage" else "outage"),
        "handoff requires a verified predecessor",
    )
    old = artifact["rows"]
    base = expand(audit)
    event = change(base, old, scene)
    if scene == "rush":
        event["cut"] = max(event["cut"], parent["event"]["end"])
        event["due"] = event["cut"] + DAY
    problem = expand(audit, event)
    problem["old"] = old
    task, initial, rules = describe(audit, problem)
    task.pop("id")
    task["handoff"] = dict(parent_task=parent["id"], prior_seal=anchor, prior_submission=digest(artifact))
    task["id"] = digest(task)
    unchanged = evaluate(task, audit, candidate(task, old))
    require(unchanged["checks"][scene]["violations"], "handoff event ineffective")
    all_orders = {j["order"] for j in problem["orders"]}
    rows = arrange(problem, old, all_orders)
    second = arrange(problem, old, all_orders, "length", "start")
    if second == rows:
        second = arrange(problem, old, all_orders, "release", "finish", 1)
    refs = [candidate(task, r) for r in (rows, second)]
    scores = [evaluate(task, audit, r) for r in refs]
    require(rows != second and all(v["feasible"] for v in scores), "handoff calibration failed")
    return dict(
        task=task,
        initial=initial,
        problem=problem,
        rules=rules,
        audit=audit,
        reference=refs[0],
        alternative=refs[1],
        reference_scores=scores,
        counterfactual=dict(
            base_task=parent["id"],
            changed_task=task["id"],
            before=before,
            unchanged=unchanged,
            reference_revision=scores[0],
            diagnostic_only=True,
        ),
    )


def process(root, source=None, model=None):
    creating = source is not None
    root = fresh(root) if creating else safe(root)
    if creating:
        data = build(source, root / "base")
        driver = LocalModel(model)
    else:
        data = open_task(root / "base")
        original = load(root / "chain.json")
    stages = []
    for i, scene in enumerate(SCENARIOS):
        if i:
            prior = root / ("run-" + stages[-1]["scene"])
            data = next_stage(data, load(prior / "submission.json"), stages[-1]["seal"], scene)
            holder = fresh(root / scene) if creating else safe(root / scene)
            for key, item in data.items():
                if key == "audit":
                    continue
                path = holder / (key + ".json")
                if creating:
                    save(path, item, True)
                else:
                    same(load(path), item, f"{scene}/{path.name}")
        dest = root / ("run-" + scene)
        if creating:
            seal = run(data, dest, driver, "B", 17)["seal"]
        else:
            seal = original["stages"][i]["seal"]
        result = replay(data, dest, seal)
        header = load(dest / "header.json")
        require(
            header["driver"]["kind"] == "model" and header["group"] == "B" and header["seed"] == 17,
            "unexpected handoff driver",
        )
        stage = dict(
            scene=scene,
            task_id=data["task"]["id"],
            run_id=header["run_id"],
            seal=seal,
            link=data["task"].get("handoff"),
            event=data["task"]["event"],
            artifact=result["candidate_hash"],
            passed=result["passed"],
            level=result["level"],
            steps=result["replayed"],
            impact=result["impact"],
        )
        stages.append(stage)
        if not result["passed"]:
            break
    outcome = dict(
        version=1,
        type="continuous_handoff",
        separate_from_matrix=True,
        context_reset_each_stage=True,
        complete=len(stages) == 3 and bool(stages[-1]["passed"]),
        stages=stages,
    )
    if creating:
        save(root / "chain.json", outcome, True)
    else:
        same(outcome, original, "chain.json")
    return outcome
