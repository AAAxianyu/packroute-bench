"""Reproduce the four same-family slices and the fictional shop, normalizing ZIP timestamps."""

import re
import sys
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook

from packroute_bench.common import fresh, save, write
from packroute_bench.materials import COLUMNS, audit


def emit(root, tables, source):
    fresh(root)
    save(root / "source.json", source)
    for i, (name, spec) in enumerate(COLUMNS.items(), 1):
        w = Workbook()
        w.properties.creator = "PackRoute"
        w.properties.created = datetime(2025, 1, 1)
        sheet = w.active
        sheet.title = name
        sheet.append(spec.split("|"))
        for row in tables[name]:
            sheet.append(row)
        raw, normalized = BytesIO(), BytesIO()
        w.save(raw)
        with ZipFile(raw) as old, ZipFile(normalized, "w") as out:
            for path in sorted(old.namelist()):
                data = old.read(path)
                if path == "docProps/core.xml":
                    data = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2025-01-01T00:00:00Z", data)
                out.writestr(ZipInfo(path, (2025, 1, 1, 0, 0, 0)), data, ZIP_DEFLATED)
        write(root / f"{name}.xlsx", normalized.getvalue())


def synthetic(root, pilot=False):
    rows = dict(
        machine=[
            [11, "Lake", "M1", 6, 160, 0.8, 31],
            [15, "Pine", "M3", 10, 125, 1, 33],
            [20, "Sand", "M4", None, 95, 1, 15],
            [25, "Reed", "M5", None, 80, 1, 22],
            [33, "Fold", "M14", None, 90, 1, 35],
        ],
        process=[["P1", "Print"], ["P2", "Coat"], ["P2b", "Coat again"], ["P5", "Bag"]],
        route=[[8, "P1-P2-P2b-P5"], [17, "P1-P2-P5"]],
        width=[[6, "A", 740], [9, "B", 860]],
        product=[[31, 6, 5, 8], [44, 9, 8, 17], [72, 6, 7, 8]],
        order=[],
    )
    ids = [103, 137, 191, 253, 271, 319, 404, 502, 546, 577, 711, 820]
    for i, n in enumerate([24, 89, 216, 318, 403, 535] if pilot else ids):
        release = datetime(2025, 4, 7) + timedelta(days=i // 4)
        days = 1 + i % 3
        rows["order"].append(
            [
                n,
                1 + i % 2,
                [31, 44, 72][i % 3],
                14500 + (n * 913) % 41700,
                release,
                release + timedelta(days=days),
                days,
                days * 1440,
            ]
        )
    source = dict(
        version=1,
        family="pilot" if pilot else "lake",
        author="PackRoute Bench contributors",
        title="Lake synthetic shop",
        origin="original fictional example",
        edition="1",
        license="CC BY 4.0",
        public=True,
        changes="original",
    )
    emit(root, rows, source)


def variants(tarigan, out):
    a = audit(tarigan)
    all_rows = {
        k: [[record[f] for f in COLUMNS[k].split("|")] for record in t.values()]
        for k, t in a["tables"].items()
    }
    for name, rule in [
        ("odd", lambda n: n % 2 == 1),
        ("even", lambda n: n % 2 == 0),
        ("first20", lambda n: n <= 20),
        ("last20", lambda n: n > 39),
    ]:
        subset = dict(all_rows, order=[o for o in all_rows["order"] if rule(o[0])])
        emit(
            out / name,
            subset,
            dict(a["source"], changes=f"Deduplicated, normalized and filtered by order No: {name}"),
        )
    synthetic(out / "lake")


if __name__ == "__main__":
    variants(Path(sys.argv[1]), Path(sys.argv[2]))
