"""B01–B08, B12. Small independent workbook perturbations and exact integer boundaries."""

import shutil
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from packroute_bench.bundle import build, candidate, compile_task, facts, open_task, reset
from packroute_bench.common import Fault, load
from packroute_bench.judge import evaluate, ticks
from packroute_bench.materials import audit
from packroute_bench.planning import expand

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


def edit(path, fn):
    book = load_workbook(path)
    fn(book)
    book.save(path)
    book.close()


class Materials(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="包材 空格 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = shutil.copytree(EX / "lake", self.root / "input")

    def test_b01_pinned(self):
        a = audit(EX / "tarigan")
        self.assertEqual(a["files"], load(ROOT / "configs" / "tarigan-sha256.json"))
        p = expand(a)
        count = facts(a, p)
        self.assertEqual(
            [count[x] for x in ("orders", "machines", "operations", "p2b", "m3_only", "duplicates")],
            [59, 15, 237, 10, 35, 5],
        )
        one, three, thirteen = [p["orders"][i - 1] for i in (1, 3, 13)]
        self.assertEqual(one["due"], three["due"])
        self.assertEqual(
            (one["due"] - one["release"], three["due"] - three["release"]), (27360 * 1200, 20160 * 1200)
        )
        self.assertEqual(thirteen["steps"][0]["durations"], {"M3": 2912604})
        self.assertEqual(thirteen["steps"][2]["durations"]["M4"], 1474302)
        self.assertEqual([x["process"] for x in thirteen["steps"]], ["P1", "P2", "P2b", "P5"])

    def test_b02_rearrange(self):
        before = compile_task(audit(self.src), "base")

        def rearrange(book):
            sheet = book.active
            rows = list(sheet.values)
            sheet.delete_rows(1, len(rows))
            sheet.append(["订单单据"])
            sheet.append(["Reordered"])
            sheet.append(list(reversed(rows[0])))
            for row in reversed(rows[1:]):
                sheet.append(
                    [v + timedelta(days=200) if isinstance(v, datetime) else v for v in reversed(row)]
                )

        old = self.src / "order.xlsx"
        edit(old, rearrange)
        old.rename(self.src / "排产.xlsx")
        after = compile_task(audit(self.src), "base")
        self.assertEqual(before["reference"]["rows"], after["reference"]["rows"])
        self.assertNotEqual(before["task"]["id"], after["task"]["id"])
        self.assertIn("排产.xlsx#order!F", after["problem"]["orders"][0]["source"]["order"])

    def test_b03_authority_and_missing(self):
        root = shutil.copytree(EX / "tarigan", self.root / "v1")
        copy = root / "6-Data Order.xlsx"
        edit(copy, lambda b: b.active.__setitem__("D3", 10000))
        with self.assertRaisesRegex(Fault, "conflicting order"):
            build(root, self.root / "refused")
        self.assertFalse((self.root / "refused").exists())
        src = load(root / "source.json")
        from packroute_bench.common import save

        save(self.root / "override.json", dict(src, authority={"order": "6-Data Order.xlsx#6-Data Order"}))
        a = audit(root, self.root / "override.json")
        self.assertTrue(any(s["status"] == "excluded" for s in a["sheets"]))
        copy.unlink()
        self.assertEqual(len(audit(root)["tables"]["order"]), 59)
        (root / "4-Width.xlsx").unlink()
        with self.assertRaisesRegex(Fault, "missing table"):
            audit(root)

    def test_b03_invalid_cells(self):
        for filename, cell, value, expected in [
            ("order", "A3", 103, "duplicate"),
            ("route", "B2", "P1-P2B", "unsupported route"),
            ("machine", "E2", 0, "MinSpeed"),
            ("order", "G2", 2, "days"),
            ("order", "D2", "=400*3", "formula"),
            ("order", "C2", 991, "unknown product"),
            ("order", "E2", "2025-02-31", "InDate"),
            ("order", "F2", "12/5/2025", "Deadline"),
            ("product", "B2", 801, "width"),
            ("order", "D2", True, "boolean"),
            ("machine", "F2", -1, "Ratio Speed"),
            ("machine", "G2", -1, "SetupTime"),
            ("product", "C2", 12, "eligible"),
            ("route", "B2", "P1--P2", "unsupported route"),
            ("order", "D2", 2**52, "Running Meter"),
        ]:
            with self.subTest(file=filename, cell=cell, value=value):
                path = self.src / (filename + ".xlsx")
                original = path.read_bytes()
                edit(path, lambda b: b.active.__setitem__(cell, value))
                with self.assertRaisesRegex(Fault, expected):
                    audit(self.src)
                path.write_bytes(original)

    def test_b04_unlicensed_custom_columns(self):
        path = self.src / "order.xlsx"
        edit(path, lambda b: b.active.__setitem__("D1", "Meters"))
        from packroute_bench.common import save
        from packroute_bench.materials import LOCAL

        save(self.root / "map.json", dict(LOCAL, columns={"order": {"Running Meter": "Meters"}}))
        data = build(self.src, self.root / "包", source=self.root / "map.json")
        self.assertFalse(data["audit"]["source"]["public"])
        mark = reset(data, self.root / "状态")
        (self.root / "状态" / mark["generation"] / "draft.json").write_text("dirty", encoding="utf8")
        again = reset(open_task(self.root / "包"), self.root / "状态")
        self.assertEqual(again["initial"], mark["initial"])
        self.assertEqual((self.root / "状态" / mark["generation"] / "draft.json").read_text(), "dirty")
        self.assertEqual(load(self.root / "状态" / again["generation"] / "draft.json"), [])

    def test_b12_boundary(self):
        item = self.src / "order.xlsx"
        item.rename(self.root / "outside.xlsx")
        item.symlink_to(self.root / "outside.xlsx")
        with self.assertRaisesRegex(Fault, "symbolic link"):
            audit(self.src)
        data = compile_task(audit(EX / "lake"), "base")
        with self.assertRaises(Fault):
            reset(data, self.src)
        with self.assertRaises(Fault):
            reset(data, self.src / ".." / "x")
        reset(data, self.root / "work")
        (self.root / "work" / "bad").symlink_to(self.src, target_is_directory=True)
        with self.assertRaisesRegex(Fault, "symbolic link"):
            reset(data, self.root / "work")
        self.assertTrue((self.root / "outside.xlsx").is_file())


class Judge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = audit(EX / "tarigan")
        cls.cases = {s: compile_task(cls.a, s) for s in ("base", "outage", "rush")}

    def test_b05_independent(self):
        for d in self.cases.values():
            self.assertNotEqual(d["reference"], d["alternative"])
            for k in ("reference", "alternative"):
                obj = deepcopy(d[k])
                obj["rows"].reverse()
                obj.update(quality={"late": 0}, impact="ignore", score=5000)
                with patch("packroute_bench.planning.arrange", side_effect=AssertionError):
                    score = evaluate(d["task"], self.a, obj)
                self.assertTrue(score["feasible"])
                self.assertIsNone(score["submitted"])
                self.assertFalse(score["export_eligible"])
                self.assertGreater(score["quality"]["late"], 0)
                self.assertEqual(score["level"], "feasible")

    def test_b06_missing_and_invalid(self):
        d = self.cases["base"]
        for rule, field, value in [
            ("duration", "end", 1000),
            ("capacity", "machine", "M1"),
            ("format", "order", True),
            ("format", "start", 1.2),
            ("format", "position", 0),
            ("format", "end", -1),
            ("format", "machine", []),
            ("process", "process", "p1"),
            ("machine", "machine", "M13"),
        ]:
            x = deepcopy(d["reference"])
            row = next(r for r in x["rows"] if (r["order"], r["position"]) == (13, 1))
            row[field] = value
            score = evaluate(d["task"], self.a, x)
            self.assertFalse(score["feasible"])
            self.assertGreater(score["checks"][rule]["violations"], 0)
            self.assertIsNone(score["quality"])
        x = deepcopy(d["reference"])
        x["rows"] = [r for r in x["rows"] if (r["order"], r["position"]) != (13, 3)]
        score = evaluate(d["task"], self.a, x)
        self.assertEqual(score["coverage"]["correct"], 236)
        self.assertEqual(score["level"], "partial")
        hit = score["evidence"][0]
        self.assertEqual((hit["source"]["process"], hit["source"]["route_id"]), ("P2b", 4))
        self.assertIn("!B6", hit["source"]["route"])
        for wrong in (dict(x, task_id="wrong"), dict(x, version=True), dict(x, rows=[]), None):
            self.assertEqual(evaluate(d["task"], self.a, wrong)["level"], "failed")

    def test_b07_tick_and_ties(self):
        d = self.cases["base"]
        self.assertEqual(ticks({"Ratio Speed": 1, "MinSpeed": 2400, "SetupTime": 0}, 5), 2)
        self.assertEqual(ticks({"Ratio Speed": 1, "MinSpeed": 2400, "SetupTime": 0}, 7), 4)
        x = deepcopy(d["reference"])
        release = d["problem"]["orders"][12]["release"]
        first = next(r for r in x["rows"] if r["order"] == 13)
        first["start"] = release - 1
        first["end"] = first["start"] + 2912605
        second = next(r for r in x["rows"] if r["order"] == 13 and r["position"] == 2)
        second["start"] = first["end"] - 1
        result = evaluate(d["task"], self.a, x)
        for rule, delta in (("release", -1), ("duration", 1), ("predecessor", -1)):
            self.assertTrue(any(e["rule"] == rule and e["delta"] == delta for e in result["evidence"]))
        # Completion exactly at an engineered absolute deadline must be on time.
        audited = deepcopy(self.a)
        obj = deepcopy(d["reference"])
        last = max((r for r in obj["rows"] if r["order"] == 1), key=lambda r: r["position"])
        final = next(t for t in d["problem"]["orders"] if t["order"] == 1)["due"]
        # Move the last operation of a trailing job to a free calendar boundary, then one tick past it.
        shift = 300 * 1728000
        audited["tables"]["order"]["1"]["Due Dates"] += shift // 1200
        last["start"] += final + shift - last["end"]
        last["end"] = final + shift
        self.assertNotIn("1", evaluate(d["task"], audited, obj)["quality"]["late_ticks"])
        last["start"] += 1
        last["end"] += 1
        self.assertEqual(evaluate(d["task"], audited, obj)["quality"]["late_ticks"]["1"], 1)

    def test_b07_nested(self):
        task = self.cases["base"]["task"]

        def score(intervals):
            rows = [
                dict(order=i, position=1, process="P1", machine="M3", start=s, end=e)
                for i, (s, e) in enumerate(intervals, 1)
            ]
            return evaluate(task, self.a, candidate(task, rows))

        for spans, count in [
            ([(1, 10), (10, 12)], 0),
            ([(1, 10), (9, 11)], 1),
            ([(1, 100), (5, 7), (8, 10)], 2),
        ]:
            self.assertEqual(score(spans)["checks"]["overlap"]["violations"], count)

    def test_b08_event(self):
        for scene in ("outage", "rush"):
            d = self.cases[scene]
            cf = d["counterfactual"]
            self.assertTrue(cf["before"]["passed"] and cf["reference_revision"]["passed"])
            self.assertGreater(cf["unchanged"]["checks"][scene]["violations"], 0)
            x = deepcopy(d["reference"])
            cut = d["task"]["event"]["cut"]
            frozen = next(r for r in x["rows"] if r["start"] < cut < r["end"])
            frozen["end"] += 1
            next(r for r in x["rows"] if r["start"] >= cut)["start"] = cut - 1
            result = evaluate(d["task"], self.a, x)
            for rule in ("cut", "frozen"):
                self.assertGreater(result["checks"][rule]["violations"], 0)
