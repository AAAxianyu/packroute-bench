"""Offline checks against shipped bytes only. No environment dependency on MLX or DataFlow."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from packroute_bench import contrast
from packroute_bench.bridge import VerifiedTurns
from packroute_bench.common import Fault, canonical, digest, load, loads
from packroute_bench.field_case import open_case
from packroute_bench.field_data import (
    CATEGORIES_FILE,
    OFFICIAL,
    collect,
    dataset,
    encoded,
    messages,
    official_categories,
    summarize,
    targeted,
    verify_dataset,
)

FIELD = Path(__file__).resolve().parents[1] / "field-data"
RAW = FIELD / "official"
DERIVED = FIELD / "derived"
ANCHOR = "9852c53fc65a02c49727d022a1b68595cd5608bcc52a35581250607579c79e22"


class Storage:
    def __init__(self, items):
        self.items = items

    def read(self, output_type):
        assert output_type == "dict"
        return self.items

    def write(self, items):
        return items


@unittest.skipUnless((DERIVED / "index.json").is_file(), "requires field-data/official and field-data/derived (first-round records with held-out material, not in the public repository)")
class Corpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (
            patch("socket.socket.connect", side_effect=AssertionError),
            patch("packroute_bench.engine.LocalModel.__init__", side_effect=AssertionError),
        ):
            cls.bundle = collect(RAW, ANCHOR)
        cls.summary = summarize(cls.bundle)
        cls.streams = dataset(cls.bundle, cls.summary)

    def test_cold_rebuild_includes_failures_and_controls(self):
        counts = verify_dataset(DERIVED, self.streams)
        self.assertEqual(counts["interactions"], 60)
        self.assertEqual(len(self.summary["controls"]), 45)
        self.assertEqual(self.summary["paired"]["pairs"], 30)
        self.assertEqual(self.summary["groups"]["control"]["reachable"]["complete"], 15)
        self.assertEqual(self.summary["totals"]["complete"] + counts["failures"], 60)
        self.assertEqual(self.summary["groups"]["split"]["heldout"]["eligible"], 0)
        self.assertEqual(self.summary["groups"]["scope"]["damaged"]["planned"], 48)
        self.assertEqual({r["receipt"]["driver"] for r in self.streams["interactions.jsonl"]}, {"model"})
        self.assertTrue(all(not r["training"] for r in self.streams["failures.jsonl"]))

    def test_turn_membership_and_holdout_intersection(self):
        rsv = {
            digest(e["request"])
            for r in self.streams["interactions.jsonl"]
            if r["split"] == "heldout"
            for e in r["events"]
        }
        rows = self.streams["training.jsonl"]
        self.assertTrue(rows)
        self.assertEqual(len(rows), len({r["id"] for r in rows}))
        for r in rows:
            self.assertEqual([m["role"] for m in r["messages"]], ["system", "user", "assistant"])
            self.assertEqual(digest(r["messages"]), r["id"])
            self.assertEqual(digest(r["messages"][:-1]), r["request_id"])
            self.assertNotIn(r["request_id"], rsv)
            self.assertEqual(r["label"], loads(r["messages"][-1]["content"]))
            self.assertIn(r["label"]["tool"], {"inspect", "edit"})
            for member in r["members"]:
                origin = self.bundle["models"][member["slot"]]
                self.assertEqual(origin["header"]["split"], "development")
                self.assertTrue(origin["gate"]["eligible"])
                e = origin["events"][member["step"] - 1]
                self.assertTrue(targeted(e, origin["score"]))
                self.assertEqual(messages(e), r["messages"])
                self.assertEqual(e["hash"], member["event"])

    def test_official_categories_cover_every_failure_and_survive_export(self):
        view = official_categories(self.summary)
        self.assertEqual(view["counts"], {OFFICIAL[0]: 0, OFFICIAL[1]: 0, OFFICIAL[2]: 24})
        self.assertEqual(view["executed"] - view["complete"], sum(view["counts"].values()))
        self.assertEqual(set(view["slots"]), {r["slot"] for r in self.summary["attempts"] if not r["complete"]})
        self.assertEqual(set(view["agent_reasons"]), {"infeasible", "unrepaired", "missing_investigation", "no_clear_recheck", "round_limit"})
        self.assertNotIn("official_categories", self.summary)
        interrupted = dict(self.summary["attempts"][0], complete=False, reason="environment", failures=["environment"])
        fake = dict(self.summary, attempts=[interrupted])
        self.assertEqual(official_categories(fake)["counts"][OFFICIAL[1]], 1)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "export"
            out.mkdir()
            for name, content in encoded(self.streams).items():
                (out / name).write_bytes(content)
            self.assertEqual(verify_dataset(out, self.streams)["interactions"], 60)
            (out / CATEGORIES_FILE).write_text(canonical(view) + "\n", encoding="utf-8")
            self.assertEqual(verify_dataset(out, self.streams)["interactions"], 60)
            (out / CATEGORIES_FILE).write_text(canonical(dict(view, counts={})) + "\n", encoding="utf-8")
            with self.assertRaises(Fault):
                verify_dataset(out, self.streams)

    def test_private_cannot_enter_public_streams(self):
        b = dict(self.bundle, cases=dict(self.bundle["cases"]))
        local = deepcopy(b["cases"]["tarigan-clean"])
        local["data"]["audit"]["source"]["public"] = False
        b["cases"]["tarigan-clean"] = local
        with self.assertRaises(Fault):
            dataset(b, self.summary)

    def test_bridge_ids_and_export_tampering(self):
        items = self.streams["dataflow-input.jsonl"]
        op = VerifiedTurns(RAW, DERIVED, ANCHOR)
        with patch("packroute_bench.field_data.collect", return_value=self.bundle):
            self.assertEqual(op.run(Storage(items)), self.streams["training.jsonl"])
            for bad in (
                [{"id": "../path"}],
                [{"id": "a" * 64}],
                items + items,
                [dict(items[0], slot="other")],
            ):
                with self.assertRaises(Fault):
                    op.run(Storage(bad))
        altered = dict(self.streams)
        altered["training.jsonl"] = []
        with self.assertRaises(Fault):
            verify_dataset(DERIVED, altered)


@unittest.skipUnless((FIELD / "contrast-summary.json").is_file(), "requires field-data/contrast (B/C records with held-out material, not in the public repository)")
class Observation(unittest.TestCase):
    def test_cold_slots_and_no_training(self):
        bundle = contrast.batch(FIELD / "contrast")
        rebuilt = summarize(bundle, contrast=True)
        self.assertEqual(rebuilt, load(FIELD / "contrast-summary.json"))
        self.assertEqual((rebuilt["totals"]["executed"], rebuilt["paired"]["pairs"]), (40, 20))
        self.assertFalse(rebuilt["totals"]["eligible"])
        self.assertEqual(rebuilt["totals"]["targets"], 56)
        for r in bundle["models"].values():
            self.assertEqual(r["header"]["split"], "heldout")
            self.assertFalse(r["gate"]["eligible"])
            for e in r["events"]:
                self.assertEqual(e["request"], contrast.render_request(e["original"], r["header"]["arm"]))

    def test_dual_request_tamper(self):
        import shutil

        root = FIELD / "contrast"
        name = next(
            s["slot"]
            for s in load(root / "protocol.json")["plan"]
            if s["arm"] == "C" and s["kind"] == "missing"
        )
        case = open_case(root / "cases" / name.rsplit("-", 2)[0])
        with tempfile.TemporaryDirectory() as tmp:
            for k in ("request", "original", "reply"):
                dest = shutil.copytree(root / "runs" / name, Path(tmp) / k)
                path = dest / "events.jsonl"
                path.chmod(0o600)
                events = [loads(line) for line in path.read_text(encoding="utf8").splitlines()]
                events[-1][k] = []
                path.write_text("".join(canonical(e) + "\n" for e in events), encoding="utf8")
                with self.assertRaises(Fault):
                    contrast.replay(case, dest)
