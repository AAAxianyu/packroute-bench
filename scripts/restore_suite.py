"""Recover an exact material descriptor from the release. This never loads a model or copies trials."""

from argparse import ArgumentParser
from pathlib import Path

from packroute_bench.common import checksum, digest, fresh, inventory, load, read, require, safe, save, write
from packroute_bench.contrast import opened as contrast_opened
from packroute_bench.field_batch import opened


def restore(batch, out):
    batch = safe(batch)
    if load(batch / "protocol.json")["version"] == "inspection-view/1":
        doc = contrast_opened(batch)["protocol"]
    else:
        doc = opened(batch, controls=False)[0]
    output = fresh(out)
    rows = []
    original = Path(__file__).resolve().parents[1] / "evidence/runs/tarigan-base-A-17/submission.json"
    for name, source in doc["sources"].items():
        case = next(slot["case"] for slot in doc["plan"] if slot["source"] == name)
        folder = batch / "cases" / case
        task = folder / "task"
        dest = fresh(output / name)
        for filename, sha in inventory(task).items():
            target = dest / "task" / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            blob = read(task / filename)
            require(digest(blob) == sha, "input changed")
            write(target, blob, True)
        row = dict(name=name, split=source["split"], task=f"{name}/task")
        if source["plan"]:
            options = [folder / "clean.json", task / "reference.json", task / "alternative.json", original]
            chosen = next((p for p in options if p.is_file() and checksum(p) == source["plan"]), None)
            require(
                chosen is not None, "original plan bytes unavailable, use your original descriptor and CSV"
            )
            write(dest / "plan.json", read(chosen), True)
            row["plan"] = f"{name}/plan.json"
        rows.append(row)
    save(output / "suite.json", dict(version=1, sources=rows))
    print(f"Restored {len(rows)} exact workbook and plan pairs. Use suite.json in the new directory.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    restore(args.root, args.out)
