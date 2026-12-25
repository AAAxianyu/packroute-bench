"""Real workbook and explicit script tests. These controls never generate model or training records."""

import csv
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from packroute_bench.bundle import open_task
from packroute_bench.cli import main
from packroute_bench.common import Fault, canonical, digest, load
from packroute_bench.contrast import render_request
from packroute_bench.engine import Script
from packroute_bench.field_batch import assert_separate, normalized
from packroute_bench.field_case import (
    compile_case,
    open_case,
    positive_actions,
    read_plan,
    reset_case,
)
from packroute_bench.field_diagnose import csv_rows
from packroute_bench.field_policy import validate_source
from packroute_bench.field_score import assess, findings
from packroute_bench.field_tools import Desk
from packroute_bench.field_trace import lock, replay, run
from packroute_bench.materials import GROUPS, audit
from packroute_bench.trace import recorded

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
LAKE = ROOT / "evidence/tasks/lake-base"
FIELD = ROOT / "field-data"


def call(*args, status=0):
    output, error = io.StringIO(), io.StringIO()
    with (
        patch("sys.argv", ["packroute", "field", *map(str, args)]),
        redirect_stdout(output),
        redirect_stderr(error),
    ):
        actual = main()
    if actual != status:
        raise AssertionError(error.getvalue() or output.getvalue())
    return json.loads((error if status == 2 else output).getvalue())


class Temp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(prefix="交付 复核 ")
        self.addCleanup(d.cleanup)
        self.out = Path(d.name)


class Intake(Temp):
    def test_aliases_same_in_preflight_and_intake_without_permission(self):
        src = shutil.copytree(EX / "lake", self.out / "自有 数据")
        path = src / "order.xlsx"
        book = load_workbook(path)
        cell = next(c for c in book.active[1] if c.value == "Running Meter")
        cell.value = "米数"
        book.save(path)
        book.close()
        config = load(src / "source.json")
        config.update(
            columns={"order": {"Running Meter": "米数"}},
            authority={"order": "order.xlsx#order"},
            groups=GROUPS,
        )
        (src / "source.json").write_text(canonical(config), encoding="utf8")
        pre = call("preflight", src)
        self.assertFalse(pre["intake_public"])
        self.assertEqual(pre["declaration"]["reason"], "changed_sample")
        with self.assertRaises(Fault):
            validate_source(audit(src))
        a = call("intake", src, self.out / "intake")
        self.assertEqual(a["summary"], pre["summary"])
        self.assertEqual(a["retained"], ["authority", "columns", "groups"])
        self.assertFalse(a["source"]["eligible_source"])
        conf = load(self.out / "intake/workbooks/source.json")
        self.assertFalse(conf["public"])
        self.assertEqual(conf["columns"], config["columns"])
        self.assertEqual(normalized(audit(src)), normalized(audit(EX / "lake")))
        call("intake", src, self.out / "blocked", "--source", src / "source.json", status=2)

    def test_alias_across_splits_refused(self):
        first = dict(split="heldout", family="f", task="t", files="a", semantic="s")
        second = dict(split="development", family="g", task="u", files="b", semantic="w")
        for k in ("semantic", "family", "task", "files"):
            with self.assertRaises(Fault):
                assert_separate({"one": first, "two": dict(second, **{k: first[k]})})

    def test_private_demo_and_html(self):
        dest = self.out / "我的 工作区"
        with (
            patch("socket.socket.connect", side_effect=AssertionError),
            patch("packroute_bench.engine.LocalModel.__init__", side_effect=AssertionError),
        ):
            r = call("demo", EX / "lake", dest)
        self.assertTrue(r["control"]["complete"])
        self.assertFalse(r["training"])
        text = (dest / "report.html").read_text(encoding="utf8")
        self.assertIn('"private":true', text)
        self.assertNotIn(str(self.out), text)
        self.assertIn("请勿分享", text)
        self.assertNotIn('src="https:', text)
        self.assertNotIn("clean.json", text)
        call("demo", EX / "lake", dest, status=2)

    def test_direct_csv_no_solver_or_driver(self):
        for name, rows, violations in [("returned", 43, 3), ("corrected", 44, 0)]:
            with (
                patch("packroute_bench.bundle.arrange", side_effect=AssertionError),
                patch("packroute_bench.engine.LocalModel.__init__", side_effect=AssertionError),
            ):
                res = call("diagnose", EX / "lake", EX / (name + ".csv"), self.out / name)
            self.assertEqual((res["rows"], res["violations"]), (rows, violations))
            self.assertEqual(res["feasible"], not violations)
            d = load(self.out / name / "diagnosis.json")
            self.assertTrue(d["private"])
            self.assertFalse(d["training"] or d["model"])
            if violations:
                self.assertEqual({i["rule"] for i in d["issues"]}, {"coverage", "duration", "process"})
                for issue in d["issues"]:
                    self.assertIn("route", issue["evidence"]["source"])
                    self.assertTrue(issue["advice"])
                self.assertIn("tick", (self.out / name / "report.html").read_text(encoding="utf8"))
        call("create", LAKE, self.out / "bad", "--plan", EX / "returned.csv", status=2)
        self.assertTrue(
            call("create", LAKE, self.out / "good", "--plan", EX / "corrected.csv")["confirmed_feasible"]
        )

    def test_bulk_bad_csv_preserves_duplicates_bad_fields_and_html_text(self):
        rows, _ = csv_rows((EX / "corrected.csv").read_bytes())
        bad = self.out / "有 空格.csv"
        with bad.open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=list(reversed(list(rows[0]))))
            writer.writeheader()
            writer.writerows([rows[0], rows[0], dict(rows[1], start="1.5", process="</script><script>")])
            writer.writerows(rows + [rows[0]] * 42)
        call("diagnose", EX / "lake", bad, self.out / "bulk")
        d = load(self.out / "bulk/diagnosis.json")
        self.assertEqual(len(d["rows"]), len(rows) + 45)
        self.assertEqual(d["rows"][2]["line"], 4)
        self.assertEqual(d["rows"][2]["row"]["start"], "1.5")
        self.assertNotIn("</script><script>", (self.out / "bulk/report.html").read_text(encoding="utf8"))
        self.assertGreater(d["score"]["omitted"], 0)
        for label in ("format", "overlap", "coverage", "unique"):
            self.assertGreater(d["score"]["checks"][label]["violations"], 0)
        self.assertEqual(len(d["issues"]), 256)

    def test_csv_structure_fails_closed(self):
        header = b"order,position,machine,process,start,end\n"
        for raw in [
            b"",
            b"bad header",
            header + b"\n",
            header + b"1,2,3,4,5",
            header + b'"bad quotes',
            header + b"\xff",
        ]:
            path = self.out / "in.csv"
            path.write_bytes(raw)
            result = call("diagnose", EX / "lake", path, self.out / "bad", status=2)
            self.assertEqual(result["error"], "materials")
            self.assertFalse((self.out / "bad").exists())


class Interaction(Temp):
    @classmethod
    def setUpClass(cls):
        cls.data = open_task(LAKE)
        cls.cases = {
            kind: compile_case(cls.data, read_plan(None, cls.data), dict(kind=kind, seed=17))
            for kind in ("clean", "duration", "process", "missing", "mixed")
        }

    def play(self, case, actions, arm="A"):
        w = Desk(case["facts"], case["draft"], arm)
        steps = [w.step(canonical(a), "stop", i) for i, a in enumerate(actions, 1)]
        return assess(case, w.snapshot(), steps, "submitted" if w.submitted else "script_end"), steps

    def test_core_lock_and_visibility(self):
        self.assertEqual(digest(lock()), load(FIELD / "lock.json")["sha256"])
        case = self.cases["mixed"]
        w = Desk(case["facts"], case["draft"], "B")
        self.assertFalse(
            any(hasattr(w, k) for k in ("case", "event", "clean", "calibration", "reference", "spec"))
        )
        req = w.request([], 16, 2560)
        self.assertEqual(req, render_request(req, "C"))
        self.assertNotIn("mismatches", req[1]["content"])
        root = self.out / "work"
        for n in [1, 2]:
            g = reset_case(case, root)
            self.assertEqual(g["generation"], f"generation-{n:06d}")
            self.assertEqual(
                set(p.name for p in (root / g["generation"]).iterdir()), {"draft.json", "facts.json"}
            )
        with self.assertRaises(Fault):
            reset_case(self.cases["duration"], root)

    def test_equivalent_fields_and_contrast_has_no_advice(self):
        c = self.cases["missing"]
        a, b = (Desk(c["facts"], c["draft"], arm) for arm in "AB")
        action = positive_actions(c)[1]
        seen = []
        for w in (a, b):
            step = w.step('{"tool":"check"}', "stop", 1)
            seen.append(findings(step["reply"]))
            w.step(canonical(action), "stop", 2)
        self.assertEqual(seen[0], seen[1])
        original = b.request([], 14, 2500)
        newer = render_request(original, "C")
        self.assertEqual(original, render_request(original, "B"))
        self.assertEqual(newer[0], original[0])
        suffix = newer[1]["content"].removeprefix(original[1]["content"])
        self.assertIn("row is missing", suffix)
        for word in ("insert", "label", "move", "machine", "submit", "choose", "edit"):
            self.assertNotIn(word, suffix)
        self.assertEqual(a.seen["free_start"], b.seen["free_start"])

    def test_reference_negative_transfer_and_alternative(self):
        for i, c in enumerate(self.cases.values()):
            score, _ = self.play(c, positive_actions(c))
            self.assertTrue(score["complete"])
            self.assertTrue(score["untouched"])
            blind, _ = self.play(c, [dict(tool="check"), dict(tool="submit")])
            self.assertEqual(blind["complete"], i == 0)
            self.assertTrue(c["calibration"]["alternative_verdict"]["feasible"])
            self.assertFalse(c["calibration"]["negative"]["feasible"])
        # One tick later may collide. A last operation after all recorded intervals is feasible.
        missing = self.cases["missing"]
        alternative = positive_actions(missing)
        alternative[-3]["start"] = max(r["end"] for r in missing["clean"]["rows"]) + 1
        score, events = self.play(missing, alternative)
        self.assertTrue(score["complete"])
        self.assertTrue(events[-3]["reply"]["ok"])

    def test_intermediate_p2b_no_other_change(self):
        case = open_case(FIELD / "p2b/case")
        r = replay(case, FIELD / "p2b/run", load(FIELD / "p2b/receipt.json")["seal"])
        self.assertEqual((r["score"]["changed"], r["score"]["hits"]), ([[13, 3]], 1))
        self.assertTrue(r["score"]["complete"])
        self.assertFalse(r["gate"]["eligible"])
        self.assertEqual(
            r["events"][1]["reply"]["result"]["free_start"], {"M4": None, "M5": 65700292, "M6": None}
        )
        self.assertEqual(r["events"][2]["changes"][0]["after"]["process"], "P2b")

    def test_irrelevant_write_then_restore_is_collateral(self):
        case = self.cases["clean"]
        r = case["draft"][0]
        fields = dict(tool="edit", order=r["order"], position=r["position"], mode="label")
        score, _ = self.play(
            case,
            [dict(tool="check"), dict(fields, label="P9"), fields, dict(tool="check"), dict(tool="submit")],
        )
        self.assertTrue(score["feasible"])
        self.assertFalse(score["complete"])
        self.assertEqual(score["changed"], [])
        self.assertEqual(score["collateral"], [[r["order"], r["position"]]])

    def test_previous_revision_and_missing_recheck(self):
        c = self.cases["missing"]
        check, a, x, _, b, y, _, submit = positive_actions(c)
        for seq in (
            [check, a, b, x, check, y, check, submit],
            [check, a, x, check, b, y, submit],
            [check, a, x, check, b, y, check],
        ):
            score, _ = self.play(c, seq)
            self.assertTrue(score["feasible"])
            self.assertFalse(score["complete"])
            self.assertTrue(score["failures"])

    def test_explicit_wrong_values_are_not_repaired_by_the_tool(self):
        for kind, field, value in [("duration", "end", 99999999), ("process", "label", "P9")]:
            c = self.cases[kind]
            check, inspect, edit, again, submit = positive_actions(c)
            wrong = dict(edit, **{field: value})
            score, events = self.play(c, [check, inspect, wrong, again, submit])
            self.assertTrue(events[2]["reply"]["ok"])
            self.assertEqual(events[2]["changes"][0]["after"]["end" if field == "end" else "process"], value)
            self.assertEqual(score["wrong_values"], [3])
            self.assertFalse(score["feasible"])
            self.assertFalse(score["complete"])
            extra = dict(wrong, value=value)
            bad, _ = self.play(c, [check, inspect, extra, submit])
            self.assertEqual(bad["invalid"], [3])

    def test_replay_seal_artifact_header_and_reply(self):
        c = self.cases["mixed"]
        path = self.out / "control"
        rec = run(c, path, Script(positive_actions(c)), "B")
        self.assertTrue(replay(c, path, rec["seal"])["score"]["complete"])
        with self.assertRaises(Fault):
            replay(c, path, "0" * 64)
        for name in (
            "submission.json",
            "draft.json",
            "score.json",
            "header.json",
            "events.jsonl",
            "seal.json",
        ):
            root = shutil.copytree(path, self.out / name)
            file = root / name
            file.chmod(0o600)
            if name == "events.jsonl":
                logs = recorded(root)
                logs[0]["reply"]["result"]["count"] = 0
                file.write_text("".join(canonical(e) + "\n" for e in logs), encoding="utf8")
            else:
                doc = load(file)
                if name == "header.json":
                    doc["seed"] = 12
                elif name == "seal.json":
                    doc["events"] = 0
                elif name == "score.json":
                    doc["complete"] = False
                else:
                    doc["rows"].pop()
                file.write_text(canonical(doc), encoding="utf8")
            with self.assertRaises(Fault):
                replay(c, root)
