"""B04, B09–B13. Controlled diagnostics are separate from the model matrix."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from packroute_bench.bridge import VerifiedRecords
from packroute_bench.bundle import build, open_task
from packroute_bench.common import Fault, canonical, digest, load, loads
from packroute_bench.engine import LocalModel, Script
from packroute_bench.experiment import plan
from packroute_bench.report import single
from packroute_bench.statistics import totals
from packroute_bench.trace import export, recorded, replay, run
from packroute_bench.workspace import Workspace

HOME = Path(__file__).resolve().parents[1]
SCHEDULE = load(HOME / "configs" / "script.json")


def change(path, data):
    path.chmod(0o644)
    path.write_text(data, encoding="utf-8")


class Trace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="离线 重放 ")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.data = build(HOME / "examples/lake", self.path / "task")
        self.run = self.path / "record"
        self.receipt = run(self.data, self.run, Script(SCHEDULE), "A", 17)

    def test_b04_complete_and_reset_replay(self):
        d = open_task(self.path / "task")
        r = replay(d, self.run, self.receipt["seal"])
        self.assertEqual(r["level"], "complete")
        self.assertTrue(r["trajectory_verified"])
        self.assertFalse(r["export_eligible"])
        with self.assertRaisesRegex(Fault, "excluded"):
            export(d, self.run, self.path / "cannot", self.receipt["seal"])
        self.assertFalse((self.path / "cannot").exists())
        self.assertEqual(sum(len(e["changes"]) for e in recorded(self.run)), r["coverage"]["expected"])
        self.assertNotIn("model", load(self.run / "header.json")["driver"]["kind"])

    def test_b09_tampering(self):
        def attack(name, filename, transform, match):
            root = shutil.copytree(self.run, self.path / name)
            path = root / filename
            change(path, transform(path.read_text()))
            with self.assertRaisesRegex(Fault, match):
                replay(self.data, root)
            with self.assertRaises(Fault):
                export(self.data, root, self.path / "excluded", self.receipt["seal"])

        attack("feedback", "events.jsonl", lambda s: s.replace('"ok":true', '"ok":false', 1), "action 1 hash")
        attack("truncated", "events.jsonl", lambda s: "\n".join(s.splitlines()[:-1]) + "\n", "final chain")
        attack("reorder", "events.jsonl", lambda s: "\n".join(reversed(s.splitlines())) + "\n", "previous")
        attack("append", "events.jsonl", lambda s: s + s, "after termination")
        attack(
            "artifact", "submission.json", lambda s: s.replace('"start":0', '"start":1', 1), "submission.json"
        )
        attack("claim", "verdict.json", lambda s: s.replace('"passed":1', '"passed":0', 1), "verdict.json")
        attack(
            "identity",
            "header.json",
            lambda s: s.replace('"kind":"script"', '"kind":"model"').replace(
                self.data["task"]["id"], "another"
            ),
            "header.task_id",
        )
        invalid = build(HOME / "examples/lake", self.path / "variant", "rush")
        with self.assertRaisesRegex(Fault, "header"):
            replay(invalid, self.run)
        with self.assertRaisesRegex(Fault, "anchor"):
            replay(self.data, self.run, "0" * 64)
        # Rehash a forged first event. Deterministic replay must still catch the forged response.
        root = shutil.copytree(self.run, self.path / "rehash")
        events = recorded(root)
        events[0]["feedback"]["ok"] = False
        events[0].pop("hash")
        events[0]["hash"] = digest(events[0])
        change(root / "events.jsonl", "".join(canonical(x) + "\n" for x in events))
        with self.assertRaisesRegex(Fault, "feedback"):
            replay(self.data, root)

    def test_b10_invalid_and_budget(self):
        path = self.path / "invalid"
        actions = [
            "{",
            "rm -rf /example",
            {"tool": "plan", "orders": []},
            {"tool": "plan", "batch": True, "sort": "due", "choose": "finish"},
            {"tool": "inspect", "order": 999},
            {"tool": "notice"},
            "x" * 2100,
        ]
        res = run(self.data, path, Script(actions), "A", 17, len(actions))
        self.assertEqual((res["level"], res["reason"]), ("failed", "round_limit"))
        self.assertTrue(all(x["feedback"]["error"] for x in recorded(path)))
        self.assertFalse(replay(self.data, path)["export_eligible"])
        path = self.path / "draft"
        run(self.data, path, Script(SCHEDULE[:-1]), "A", 17, 3)
        v = replay(self.data, path)
        self.assertTrue(v["feasible"])
        self.assertFalse(v["passed"])
        self.assertEqual(v["level"], "partial")
        self.assertFalse((path / "submission.json").exists())
        with self.assertRaisesRegex(Fault, "rounds"):
            run(self.data, self.path / "budget", Script(SCHEDULE), "A", 17, 17)

    def test_b10_fault_attribution(self):
        with self.assertRaises(Fault) as e:
            LocalModel(self.path / "absent")
        self.assertEqual(e.exception.kind, "environment")
        with patch.object(Script, "generate", side_effect=RuntimeError("inference unavailable")):
            res = run(self.data, self.path / "env", Script(SCHEDULE))
        self.assertEqual((res["reason"], res["level"]), ("environment", "unassessable"))
        self.assertEqual(load(self.path / "env" / "fault.json")["seq"], 1)
        self.assertEqual(replay(self.data, self.path / "env")["cause"], "environment")
        with patch("packroute_bench.trace.evaluate", side_effect=RuntimeError("scorer")):
            with self.assertRaises(Fault) as exc:
                run(self.data, self.path / "judge", Script(SCHEDULE))
        self.assertEqual(exc.exception.kind, "scorer")
        self.assertTrue((self.path / "judge" / "scorer-fault.json").is_file())
        self.assertFalse((self.path / "judge" / "seal.json").exists())
        path = next((self.path / "task" / "inputs").glob("*.xlsx"))
        path.unlink()
        with self.assertRaisesRegex(Fault, "missing"):
            open_task(self.path / "task")

    def test_b08_notice_undo(self):
        for scene in ("outage", "rush"):
            data = build(HOME / "examples/lake", self.path / scene, scene)
            ws = Workspace(data, "B")
            self.assertNotIn("event", ws.status())
            self.assertNotIn("event.insert", canonical(ws.view))
            self.assertFalse(ws.step('{"tool":"submit"}', 1, "stop")["feedback"]["ok"])
            initial = ws.state["draft"]
            ws.step('{"tool":"notice"}', 2, "stop")
            self.assertEqual(ws.status()["event"]["kind"], scene)
            batch = ws.status()["pending_batches"][0]
            plan = dict(tool="plan", batch=batch, sort="due", choose="start")
            ws.step(canonical(plan), 3, "stop")
            self.assertNotEqual(initial, ws.state["draft"])
            ws.step('{"tool":"undo"}', 4, "stop")
            self.assertEqual(ws.state["draft"], initial)

    def test_b12_html_and_symlinks(self):
        src = shutil.copytree(HOME / "examples/lake", self.path / "malicious")
        marker = "</script><script>alert(1)</script>"
        book = load_workbook(src / "machine.xlsx")
        book.active["B2"] = marker
        book.save(src / "machine.xlsx")
        book.close()
        custom = build(src, self.path / "html")
        actions = [{"tool": "inspect", "machine": "M1"}] + SCHEDULE
        run(custom, self.path / "test", Script(actions))
        single(custom, self.path / "test", self.path / "report")
        text = (self.path / "report" / "report.html").read_text()
        self.assertNotIn(marker, text)
        self.assertIn(r"\u003c/script\u003e", text)
        (self.path / "link").symlink_to(self.run, target_is_directory=True)
        with self.assertRaisesRegex(Fault, "symbolic"):
            replay(self.data, self.path / "link")
        for x in ['{"x":NaN}', '{"x":1,"x":2}', "1e999", "Infinity"]:
            with self.assertRaises(Fault):
                loads(x)

    def test_b13_plan(self):
        all_cells = plan()
        self.assertEqual(len(all_cells), 108)
        self.assertEqual(len(set(x["slot"] for x in all_cells)), 108)
        self.assertEqual(plan(True), all_cells[:12])
        missing = [dict(c, passed=0, cause="missing", executed=False) for c in all_cells]
        self.assertEqual(totals(missing)["not_run"], 108)
        self.assertEqual(totals(missing)["tasks"], 18)

    def test_bridge_allowlist(self):
        class Input:
            def read(self, output_type):
                return [{"slot": "tarigan-base-A-17"}]

            def write(self, data):
                return data

        if not (HOME / "evidence" / "receipts" / "tarigan-base-A-17.json").exists():
            self.skipTest("requires local model evidence")
        op = VerifiedRecords(HOME / "evidence")
        verified = op.run(Input())
        self.assertEqual(
            verified[0]["run_id"], load(HOME / "evidence" / "receipts" / "tarigan-base-A-17.json")["run_id"]
        )
        with patch.object(Input, "read", return_value=[{"slot": "../outside"}]):
            with self.assertRaisesRegex(Fault, "unknown slot"):
                op.run(Input())
