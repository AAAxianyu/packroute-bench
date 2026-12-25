"""Optional integration boundaries. Importing the core never loads DataFlow or pandas."""

import re

from .bundle import open_task
from .common import checksum, load, require, safe
from .trace import replay

COMMIT = "68e5de6ecf1627425f3e3cbf896341aa053c4846"
MK01 = "95a8bdd3e2d594a19a959e0b427c2b3a84b1c8b78a50a15b9af9dcf4084c3e0a"


def mk01(path):
    """Adapt the separately obtained, hash-pinned flexible job-shop instance. No inferred deadlines."""
    require(checksum(path) == MK01, "mk01: check the file, commit and CC BY-SA 4.0 license")
    raw = load(path)
    jobs, options, machines = {}, {}, set()
    for record in raw["operations"]:
        m = record["machine"]
        machines.add(m)
        options.setdefault(record["operation"], {})[m] = record["duration"]
    for edge in raw["precedences"]:
        seq = jobs.setdefault(edge["job"], [edge["before"]])
        require(seq[-1] == edge["before"], "mk01 chain not contiguous")
        seq.append(edge["after"])
    graph = []
    for j, seq in sorted(jobs.items()):
        for pos, op in enumerate(seq, 1):
            graph.append(
                dict(
                    order=j,
                    position=pos,
                    process=op,
                    predecessor=pos - 1 if pos > 1 else None,
                    durations={str(m): d for m, d in options[op].items()},
                )
            )
    combos = sum(len(row["durations"]) for row in graph)
    require((len(jobs), len(machines), len(graph), combos) == (10, 6, 55, 115), "mk01 cardinality")
    return dict(
        version=1,
        job_count=len(jobs),
        machine_count=len(machines),
        operations=len(graph),
        options=combos,
        family=raw["family_long"],
        instance="mk01",
        commit=COMMIT,
        sha256=MK01,
        license="CC BY-SA 4.0",
        due_dates=None,
        late=None,
        tardiness=None,
        applicable=["precedence", "machine", "duration"],
        graph=graph,
    )


class VerifiedRecords:
    """Use a fixed local root and the receipt index as allowlist, never paths from storage."""

    def __init__(self, evidence):
        self.root = safe(evidence)

    def run(self, storage):
        protocol = load(self.root / "protocol.json")
        from .common import same
        from .experiment import plan

        same(protocol["plan"], plan(protocol["quick_only"]), "bridge plan")
        slots = {s["slot"]: s for s in protocol["plan"]}
        rows = []
        for row in storage.read(output_type="dict"):
            name = row.get("slot")
            require(
                type(name) is str and name in slots and re.fullmatch(r"[-a-zA-Z0-9]+", name), "unknown slot"
            )
            cell = slots[name]
            receipt = load(self.root / "receipts" / f"{name}.json")
            same(receipt["cell"], cell, "bridge receipt")
            task = open_task(self.root / "tasks" / cell["task"], protocol["tasks"][cell["task"]])
            run_root = self.root / "runs" / name
            h = load(run_root / "header.json")
            require(
                h["driver"]["kind"] == "model" and h["group"] == cell["group"] and h["seed"] == cell["seed"],
                "slot and driver metadata mismatch",
            )
            result = replay(task, run_root, receipt["seal"])
            rows.append(
                dict(
                    slot=name,
                    task_id=result["task_id"],
                    run_id=result["run_id"],
                    passed=result["passed"],
                    level=result["level"],
                    export_eligible=result["export_eligible"],
                    evidence=f"runs/{name}/verdict.json",
                    seal=receipt["seal"],
                )
            )
        return storage.write(rows)


def dataflow_operator(evidence):
    """Factory for OpenDCAI/DataFlow commit 3025ae6a7928ce08203ad93860d07de69e3ed061."""
    from dataflow.core.operator import OperatorABC

    class PackRouteOperator(OperatorABC):
        def run(self, storage):
            return VerifiedRecords(evidence).run(storage)

    return PackRouteOperator()


class VerifiedTurns:
    """Only exact, newly verified training candidates are exposed to caller-selected IDs."""

    def __init__(self, evidence, exported, anchor=None):
        self.evidence, self.exported = safe(evidence), safe(exported)
        self.anchor = anchor

    def run(self, storage):
        from .field_data import collect, dataset, summarize, verify_dataset

        ids, seen = [], set()
        for row in storage.read(output_type="dict"):
            require(
                type(row) is dict
                and set(row) == {"id"}
                and type(row["id"]) is str
                and re.fullmatch("[a-f0-9]{64}", row["id"])
                and row["id"] not in seen,
                "expected distinct training message ids",
            )
            ids.append(row["id"])
            seen.add(row["id"])
        require(ids, "no message ids supplied")
        bundle = collect(self.evidence, self.anchor)
        rows = dataset(bundle, summarize(bundle))
        verify_dataset(self.exported, rows)
        available = {r["id"]: r for r in rows["training.jsonl"]}
        require(seen <= available.keys(), "unknown or excluded training id")
        return storage.write([available[uid] for uid in ids])


def field_operator(evidence, exported, anchor=None):
    """OpenDCAI/DataFlow operator. Input IDs are not paths or trusted row values."""
    from dataflow.core.operator import OperatorABC

    class PackRouteTurns(OperatorABC):
        def run(self, storage):
            return VerifiedTurns(evidence, exported, anchor).run(storage)

    return PackRouteTurns()
