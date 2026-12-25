import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from packroute_bench.common import Fault, loads
from packroute_bench.field_interact import interaction, verify
from packroute_bench.trace import recorded

CASE = Path(__file__).resolve().parents[1] / "field-data/p2b/case"


class External(unittest.TestCase):
    def play(self, raw, rounds=16):
        dest = tempfile.TemporaryDirectory()
        self.addCleanup(dest.cleanup)
        self.root = Path(dest.name)
        stream = io.StringIO()
        with patch("sys.stdin", io.StringIO(raw)), redirect_stdout(stream):
            result = interaction(CASE, self.root, "B", rounds)
        for line in stream.getvalue().splitlines():
            msg = loads(line)
            self.assertEqual(set(msg), {"type", "origin", "seq", "messages"})
            self.assertEqual([m["role"] for m in msg["messages"]], ["system", "user"])
            self.assertNotIn("clean.json", line)
        self.assertEqual(result, verify(CASE, self.root, result["anchor"]))
        self.assertFalse(result["training"])
        return result

    def test_real_time_then_script(self):
        raw = (CASE.parents[2] / "configs/field-control.json").read_text(encoding="utf8")
        import json

        result = self.play("".join(json.dumps(a) + "\n" for a in loads(raw)))
        self.assertTrue(result["complete"])
        self.assertEqual(result["steps"], 5)
        with self.assertRaises(Fault):
            verify(CASE, self.root, "1" * 64)
        journal = self.root / "exchange.jsonl"
        journal.write_text(
            journal.read_text(encoding="utf8").replace("observation", "forged", 1), encoding="utf8"
        )
        with self.assertRaises(Fault):
            verify(CASE, self.root)

    def test_rejected_input_raw_and_eof(self):
        r = self.play(' {"tool":"check"} \nnot valid json\n')
        self.assertFalse(r["complete"])
        self.assertEqual(r["reason"], "script_end")
        self.assertEqual(r["invalid"], [2])
        self.assertEqual(recorded(self.root / "run")[0]["response"], ' {"tool":"check"} ')

    def test_round_limit_and_empty(self):
        r = self.play("x" * 3000 + "\n", 1)
        self.assertEqual(r["reason"], "round_limit")
        self.assertEqual(r["invalid"], [1])
        with self.assertRaises(Fault):
            self.play("")
