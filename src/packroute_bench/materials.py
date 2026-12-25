"""Parse six logical tables by content. No spreadsheet calculation or external links."""

import math
import re
from datetime import date, datetime
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile

from defusedxml.ElementTree import iterparse
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .common import Fault, digest, integer, load, read, require, safe

COLUMNS = {
    "machine": "No|Machine Name|Code|Color|MinSpeed|Ratio Speed|SetupTime",
    "process": "Code|Process",
    "route": "No|Routing",
    "width": "No|Tipe Press Roll|Lebar Bahan",
    "product": "No|Lebar Bahan|Jumlah Warna|Routing",
    "order": "No|Prioritas|Tipe Produk|Running Meter|InDate|Deadline|Day|Due Dates",
}
KEY = {"machine": "Code", "process": "Code"}
GROUPS = {
    "P1": ["M1", "M2", "M3"],
    "P2": ["M4", "M5", "M6"],
    "P3": ["M7", "M8"],
    "P4": ["M9", "M10", "M11", "M12", "M13"],
    "P5": ["M14", "M15"],
}
GROUPS["P2b"] = GROUPS["P2"]
LOCAL = dict(
    version=1,
    family="private",
    author="local",
    title="Local evaluation",
    origin="local use",
    edition="unspecified",
    license="private",
    changes="unspecified",
    public=False,
)


def check(ok, message):
    require(ok, message, "materials")


def declaration(src):
    check(
        type(src) is dict and set(LOCAL) <= set(src) <= set(LOCAL) | {"columns", "authority", "groups"},
        "source.json: use the source template, unknown or missing fields",
    )
    check(
        type(src["version"]) is int and src["version"] == 1 and type(src["public"]) is bool,
        "source.json: expected version 1 and public boolean",
    )
    for name in set(LOCAL) - {"version", "public"}:
        check(type(src[name]) is str and 0 < len(src[name].strip()) <= 512, f"source.json: {name}")
    authority = src.get("authority", {})
    check(
        type(authority) is dict
        and set(authority) <= set(COLUMNS)
        and all(type(x) is str for x in authority.values()),
        "authority must map table to file#sheet",
    )
    aliases = src.get("columns", {})
    check(type(aliases) is dict and set(aliases) <= set(COLUMNS), "columns: unknown table")
    for name, amap in aliases.items():
        check(
            type(amap) is dict
            and set(amap) <= set(COLUMNS[name].split("|"))
            and all(type(v) is str and v.strip() for v in amap.values()),
            f"columns.{name}: invalid alias",
        )
    groups = src.get("groups", GROUPS)
    check(
        type(groups) is dict and groups and groups.get("P2") == groups.get("P2b"),
        "groups: P2 and P2b must share machines",
    )
    for code, members in groups.items():
        check(
            code in GROUPS
            and type(members) is list
            and members
            and all(type(m) is str and m for m in members)
            and len(set(members)) == len(members),
            f"groups: {code} requires unique machine codes",
        )
    return src


def guard(blob):
    with ZipFile(BytesIO(blob)) as z:
        infos = z.infolist()
        check(
            len(infos) <= 512
            and len(set(z.namelist())) == len(infos)
            and sum(i.file_size for i in infos) <= 20 << 20,
            "XLSX archive limits or duplicate member",
        )
        for info in infos:
            name = info.filename
            p = PurePosixPath(name)
            check(
                not p.is_absolute()
                and ".." not in p.parts
                and "\\" not in name
                and not name.lower().endswith((".bin", ".vba"))
                and "externallinks/" not in name.lower(),
                "unsafe XLSX member, macro or external workbook",
            )
            if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                count = 0
                for _, elem in iterparse(z.open(info)):
                    if elem.tag.endswith("}c"):
                        count += 1
                        ref = elem.get("r", "")
                        check(
                            count <= 40000 and re.fullmatch(r"[A-Z]{1,2}[1-9]\d{0,3}", ref),
                            f"{name}: cell limit or invalid coordinate {ref}",
                        )
                    elem.clear()


def value(kind, name, cell, loc):
    v = cell.value
    error = f"{loc}: invalid {name}"
    check(cell.data_type not in {"e", "f"} and type(v) is not bool, error + " (formula/error/boolean)")
    if name == "Color" and v is None:
        return None
    if name in {"Deadline", "InDate"}:
        try:
            if type(v) is str and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                v = date.fromisoformat(v)
            if type(v) is datetime and v.time() == datetime.min.time():
                v = v.date()
            check(type(v) is date, error + " (use midnight or YYYY-MM-DD)")
            return v.isoformat()
        except ValueError as exc:
            raise Fault(error, "materials") from exc
    if name in {"Machine Name", "Code", "Process"} or (kind == "route" and name == "Routing"):
        check(type(v) is str and 1 <= len(v.strip()) <= 256, error)
        if name == "Code":
            check(re.fullmatch("[A-Za-z0-9_.]{1,32}", v.strip()), error)
        return v.strip()
    if kind == "width" and name == "Tipe Press Roll" and type(v) is str:
        check(0 < len(v.strip()) <= 64, error)
        return v.strip()
    if name in {"SetupTime", "MinSpeed", "Ratio Speed", "Running Meter"} or (
        kind == "width" and name == "Lebar Bahan"
    ):
        check(
            type(v) in {float, int}
            and math.isfinite(v)
            and 0 <= v <= 10**9
            and (name == "SetupTime" or v > 0),
            error,
        )
        return int(v) if int(v) == v else v
    check(
        integer(v, 0 if name in {"Day", "Due Dates", "Prioritas", "Color", "Jumlah Warna"} else 1, 10**9),
        error,
    )
    return v


def table(sheet, ref, src):
    sheet.reset_dimensions()
    header = None
    rows, points = {}, {}
    for idx, row in enumerate(sheet.iter_rows(), 1):
        check(idx <= 5000 and len(row) <= 64, f"{ref}: row/column limit 5000×64")
        if not any(c.value is not None for c in row):
            continue
        if header is None:
            check(idx <= 32, f"{ref}: expected header in first 32 rows")
            cells = [str(c.value).strip() if c.value is not None else "" for c in row]
            for kind, spec in COLUMNS.items():
                names = spec.split("|")
                labels = [src.get("columns", {}).get(kind, {}).get(n, n) for n in names]
                if sorted(x for x in cells if x) == sorted(labels):
                    check(len(set(labels)) == len(names), f"{ref}: column alias collision")
                    header = {n: cells.index(label) for n, label in zip(names, labels)}
                    hrow = idx
                    break
            continue
        check(
            all(i in header.values() or cell.value is None for i, cell in enumerate(row)),
            f"{ref}!{idx}: extra data",
        )
        data, point = {}, {}
        for n, col in header.items():
            loc = f"{ref}!{get_column_letter(col + 1)}{idx}"
            check(col < len(row) or n == "Color", f"{loc}: missing {n}")
            data[n] = value(kind, n, row[col], loc) if col < len(row) else None
            point[n] = loc
        key = str(data[KEY.get(kind, "No")])
        check(key not in rows, f"{ref}!{idx}: duplicate {kind} key {key}")
        rows[key], points[key] = data, point
    check(header and rows, f"{ref}: missing header or empty table, check column names")
    if kind == "machine":
        check(len({r["No"] for r in rows.values()}) == len(rows), f"{ref}: duplicate machine No")
    return dict(
        table=kind, sheet=ref, header=hrow, count=len(rows), semantic_hash=digest(rows), points=points
    ), rows


def audit(root, source=None):
    root = safe(root)
    check(root.is_dir(), "provide an XLSX directory")
    default = safe(root / "source.json")
    src = declaration(load(source) if source else (load(default) if default.exists() else LOCAL.copy()))
    files, sheets, values = {}, [], {}
    paths = sorted(p for p in root.iterdir() if p.suffix.lower() in {".xlsx", ".xlsm", ".xls"})
    check(1 <= len(paths) <= 12, "expected 1–12 XLSX files")
    for path in paths:
        check(
            path.suffix.lower() == ".xlsx" and "#" not in path.name and "\\" not in path.name,
            f"{path.name}: use plain XLSX names without # or backslash",
        )
        try:
            blob = read(path, 4 << 20)
            files[path.name] = digest(blob)
            guard(blob)
            book = load_workbook(BytesIO(blob), read_only=True, keep_links=False, data_only=False)
            try:
                check(
                    len(book.worksheets) <= 12 and len(sheets) + len(book.worksheets) <= 24, "too many sheets"
                )
                for sheet in book.worksheets:
                    ref = f"{path.name}#{sheet.title}"
                    info, values[ref] = table(sheet, ref, src)
                    sheets.append(info)
            finally:
                book.close()
        except Exception as exc:
            raise Fault(f"{path.name}: {exc}", "materials") from exc
    chosen, tables, points = {}, {}, {}
    for kind in COLUMNS:
        copies = [s for s in sheets if s["table"] == kind]
        check(copies, f"missing table {kind}: {COLUMNS[kind]}")
        auth = src.get("authority", {}).get(kind)
        if auth is None:
            check(
                len({s["semantic_hash"] for s in copies}) == 1,
                f"conflicting {kind} sheets {', '.join(s['sheet'] for s in copies)}; specify authority",
            )
        main = next((s for s in copies if s["sheet"] == auth), None) if auth is not None else copies[0]
        check(main, f"{kind}: authority {auth} does not match a sheet")
        chosen[kind] = main["sheet"]
        tables[kind], points[kind] = values[main["sheet"]], main["points"]
        for s in copies:
            s["status"] = (
                "chosen"
                if s == main
                else ("duplicate" if s["semantic_hash"] == main["semantic_hash"] else "excluded")
            )
    validate(tables, points, src.get("groups", GROUPS))
    return dict(
        version=1, source=src, files=files, sheets=sheets, selected=chosen, tables=tables, points=points
    )


def validate(t, points, groups):
    for code, row in t["machine"].items():
        if code in groups.get("P1", []):
            check(row["Color"] is not None, f"{points['machine'][code]['Color']}: printing capacity required")
    for k, row in t["route"].items():
        codes = [c.strip() for c in row["Routing"].split("-")]
        check(
            len(codes) <= 32 and all(c and c in t["process"] and c in groups for c in codes),
            f"{points['route'][k]['Routing']}: unsupported route {row['Routing']}",
        )
        for c in codes:
            check(
                any(m in t["machine"] for m in groups[c]),
                f"{points['route'][k]['Routing']}: no machine for {c}",
            )
    for k, row in t["product"].items():
        for field, table_name in (("Lebar Bahan", "width"), ("Routing", "route")):
            check(str(row[field]) in t[table_name], f"{points['product'][k][field]}: unknown {table_name}")
        if "P1" in [c.strip() for c in t["route"][str(row["Routing"])]["Routing"].split("-")]:
            check(
                any(
                    m in t["machine"] and t["machine"][m]["Color"] >= row["Jumlah Warna"]
                    for m in groups["P1"]
                ),
                f"{points['product'][k]['Jumlah Warna']}: no eligible P1 machine",
            )
    for k, row in t["order"].items():
        p = points["order"][k]
        check(str(row["Tipe Produk"]) in t["product"], f"{p['Tipe Produk']}: unknown product")
        days = (date.fromisoformat(row["Deadline"]) - date.fromisoformat(row["InDate"])).days
        check(
            days == row["Day"] and days * 1440 == row["Due Dates"],
            f"{p['Day']} / {p['Due Dates']}: expected {days} days and {days * 1440} minutes",
        )
