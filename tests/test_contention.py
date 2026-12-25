"""Independent scheduling-order counterexample and public-only script replay."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from packroute_bench.bundle import open_task
from packroute_bench.common import Fault, load
from packroute_bench.field_contention import generate, locate, verify
from packroute_bench.field_interact import verify as verify_client

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "field-data/contention"


class Contention(unittest.TestCase):
    def test_public_candidate_first_hit_and_dual_replay(self):
        result = verify(EX)
        self.assertEqual(result["pair"], [[24, 1], [49, 1]])
        self.assertEqual((result["examined"], result["candidates"]), (3171, 4971))
        self.assertFalse(result["training"])
        graph = load(EX / "comparison.json")["graph"]
        self.assertEqual([q["deadline"] for q in graph["windows"]], [46378192, 38748144])
        self.assertEqual(len(graph["branches"]), 3)
        self.assertEqual([len(b["continuations"]) for b in graph["branches"]], [0, 1, 1])
        for name, count, steps in [("greedy", 1, 6), ("scarce", 2, 9)]:
            r = verify_client(EX / "case", EX / name, result["outcomes"][name]["anchor"])
            self.assertEqual((r["hits"], r["steps"]), (count, steps))
            self.assertEqual(r["complete"], name == "scarce")
            self.assertFalse(r["training"])

    def test_new_workbook_and_branch_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "trial"
            result = generate(ROOT / "evidence/tasks/lake-base", path)
            self.assertEqual(result["pair"], [[319, 2], [577, 2]])
            self.assertTrue(result["outcomes"]["scarce"]["complete"])
            html = path / "index.html"
            html.write_text(html.read_text(encoding="utf8") + " ", encoding="utf8")
            with self.assertRaises(Fault):
                verify(path, result["anchor"])

    def test_reject_event_and_no_candidate(self):
        data = open_task(ROOT / "evidence/tasks/lake-base")
        changed = deepcopy(data)
        changed["task"]["scenario"] = "rush"
        with self.assertRaises(Fault):
            locate(changed, data["reference"])
        with self.assertRaises(Fault):
            locate(data, dict(rows=[]))
