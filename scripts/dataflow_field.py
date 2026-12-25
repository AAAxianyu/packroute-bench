"""Run in the optional OpenDCAI/DataFlow environment from the unpacked product root."""

from argparse import ArgumentParser
from pathlib import Path

from packroute_bench.bridge import field_operator
from packroute_bench.common import fresh, loads, same


def run():
    from dataflow.utils.storage import FileStorage

    p = ArgumentParser(
        description="Verify PackRoute training turns through a local DataFlow FileStorage round-trip"
    )
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("field-data/official"))
    p.add_argument("--dataset", type=Path, default=Path("field-data/derived"))
    p.add_argument("--anchor")
    args = p.parse_args()
    store = FileStorage(
        first_entry_file_name=str(args.dataset / "dataflow-input.jsonl"),
        cache_path=str(fresh(args.out)),
        file_name_prefix="packroute",
        cache_type="jsonl",
    )
    field_operator(args.root, args.dataset, args.anchor).run(store.step())
    records = store.step().read(output_type="dict")
    expected = [
        loads(line) for line in (args.dataset / "training.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    same(records, expected, "DataFlow training turn round trip")
    print(f"DataFlow verified {len(expected)} labelled turns with exact provenance and messages")


if __name__ == "__main__":
    run()
