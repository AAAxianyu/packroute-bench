"""B10/B13 and a separate positive control. These tests never infer or imitate a model run."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from packroute_bench.bundle import open_task
from packroute_bench.common import Fault, canonical, checksum, load
from packroute_bench.handoff import process as handoff
from packroute_bench.matrix import verify
from packroute_bench.repair import Station, finalize, setup
from packroute_bench.repair import process as repair
from packroute_bench.trace import export, recorded, replay

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


@unittest.skipUnless(
    (EVIDENCE / "extra" / "stress" / "seal.json").exists(), "requires an unpacked evidence release"
)
class Experiments(unittest.TestCase):
    def test_d011_script_positive_control(self):
        # Scripted only. Never append to actual model logs or export these actions.
        _, data, old, damaged, initial = setup(EVIDENCE)
        station = Station(data, damaged)
        actions = [dict(tool="check")]
        for j, i, rule in [(3, 1, "duration"), (13, 3, "coverage")]:
            actions.extend(
                [
                    dict(tool="inspect", order=j, position=i),
                    dict(tool="repair", order=j, position=i, rule=rule),
                ]
            )
        actions.append(dict(tool="submit"))
        events = [station.step(canonical(a), "stop", n) for n, a in enumerate(actions, 1)]
        verdict = finalize(station, old, initial, "submitted", events)
        self.assertTrue(all(e["feedback"]["ok"] for e in events))
        self.assertTrue(verdict["passed"] and verdict["diagnoses_exact"])
        self.assertEqual(len({r["order"] for r in old if r["order"] not in {3, 13}}), 57)
        self.assertTrue(verdict["untouched_orders_preserved"])
        self.assertEqual(verdict["restored_changes"], 2)
        self.assertEqual(verdict["business"]["coverage"]["correct"], 237)
        self.assertEqual(verdict["business"]["quality"]["late"], 28)
        self.assertFalse(verdict["business"]["export_eligible"])

    def test_model_repair_failure_and_chain(self):
        extra = EVIDENCE / "extra"
        result = repair(EVIDENCE, extra / "repair")
        self.assertFalse(result["passed"])
        self.assertEqual(result["localized"], [])
        events = recorded(extra / "repair")
        self.assertEqual(len(events), 16)
        self.assertEqual(sum(x["before"] == x["after"] for x in events), 14)
        self.assertEqual(len({canonical(e["action"]) for e in events[1:]}), 1)
        self.assertEqual(sum(not x["changes"] for x in events), 16)
        chain = handoff(extra / "chain")
        self.assertTrue(chain["complete"])
        base, down, rush = chain["stages"]
        self.assertEqual(down["link"]["prior_submission"], base["artifact"])
        self.assertEqual(rush["link"]["prior_submission"], down["artifact"])
        self.assertGreaterEqual(rush["event"]["cut"], down["event"]["end"])
        self.assertTrue(rush["impact"]["rush_on_time"])

    def test_true_export_and_offline_replay(self):
        data = open_task(EVIDENCE / "tasks" / "tarigan-base")
        good = EVIDENCE / "runs" / "tarigan-base-A-17"
        bad = EVIDENCE / "extra" / "stress"
        with (
            patch("socket.socket.connect", side_effect=AssertionError),
            patch("packroute_bench.engine.LocalModel.__init__", side_effect=AssertionError),
        ):
            self.assertFalse(replay(data, good)["export_eligible"])
            with tempfile.TemporaryDirectory() as dest:
                root = Path(dest)
                with self.assertRaises(Fault):
                    export(data, good, root / "no_anchor", None)
                for name, path in [("positive", good), ("failure", bad)]:
                    info = export(data, path, root / name, checksum(path / "seal.json"))
                    self.assertEqual(info["group"], name)
                    example = load(root / name / (name + ".jsonl"))
                    self.assertEqual(example["verdict"]["export_eligible"], name == "positive")
                    self.assertNotIn("reference.json", canonical(example))
                    self.assertNotIn(str(ROOT), canonical(example))

    def test_b13_release_denominators(self):
        report = verify(EVIDENCE)
        self.assertEqual((report["verified"], report["totals"]["steps"]), (108, 366))
        for group in ("A", "B"):
            self.assertEqual(report["groups"][group]["tasks"], 18)
            self.assertEqual(report["groups"][group]["actual"], 54)
        self.assertEqual(len(report["additional"]), 5)
