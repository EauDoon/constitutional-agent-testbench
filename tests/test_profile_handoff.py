"""Recipient-side profile handoff tests with the shipped synthetic release fixtures."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase

from constitutional_agent_testbench import handoff, joint, profiles
from constitutional_agent_testbench.common import JsonInputError
from constitutional_agent_testbench.workflow import WorkflowInputError
from test_joint_qualification import asset, delivery_pair, scope


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class HandoffTests(TestCase):
    @classmethod
    def setUpClass(cls):
        before, after = (asset(f"release-approval/policy-{side}.json") for side in ("before", "after"))
        cases = asset("definition-review/challenge-suite.json")["cases"]
        a, b, c = (
            delivery_pair(name, previous, successor, cases)
            for name, previous, successor in (("a", before, after), ("b", after, before), ("c", before, after))
        )
        roster, delivery = scope(a=a, b=b, c=c)
        catalog = profiles.catalog({"legacy": before, "current": after})
        selection = profiles.request(roster, catalog, {"max_profiles": 2, "together": [["a", "c"]]})
        plan = profiles.plan(roster, delivery, catalog, selection)
        cls.source = (roster, delivery, catalog, selection, plan)
        cls.manifest = handoff.manifest(*cls.source)
        cls.parts = {
            (name, k): profiles.export(*cls.source, name, k)
            for name in ("legacy", "current")
            for k in profiles.COMPONENTS
        }

    @staticmethod
    def inspect(manifest, parts):
        return handoff.audit(manifest, [(n, k, v) for (n, k), v in parts.items()], lambda v: v)

    def test_manifest_matches_independent_native_exports(self):
        self.assertEqual(self.manifest["plan_digest"], fingerprint(self.source[-1]))
        self.assertNotIn("Synthetic release approval example", json.dumps(self.manifest))
        seen = []
        for name, row in self.manifest["profiles"].items():
            self.assertEqual(
                row["components"], {k: fingerprint(self.parts[name, k]) for k in profiles.COMPONENTS}
            )
            seen.extend(row["consumers"])
        self.assertCountEqual(seen, ["a", "b", "c"])
        report = self.inspect(self.manifest, self.parts)
        self.assertTrue(report["ready"])
        self.assertEqual(report["native_replay"], {"current": True, "legacy": True})
        self.assertFalse(report["needed"])
        self.assertEqual(report, self.inspect(self.manifest, dict(reversed(list(self.parts.items())))))

    def test_two_valid_groups_swapped_or_duplicated(self):
        for second, expected in (("current", 4), ("legacy", 8)):
            parts = {(n, k): self.parts[second if n == "current" else "current", k] for n, k in self.parts}
            for n in ("current", "legacy"):
                native = joint.verify(
                    *(parts[n, k] for k in ("roster", "delivery", "policy", "qualification"))
                )
                self.assertTrue(native["verified"])
                self.assertEqual(native["recomputed_decision"], "qualified")
            result = self.inspect(self.manifest, parts)
            self.assertFalse(result["ready"])
            self.assertEqual(len(result["needed"]), expected)
            self.assertTrue(all(r["reason"] == "mismatch" for r in result["needed"]))

    def test_no_files_and_one_bad_file_have_precise_repair_requests(self):
        empty = self.inspect(self.manifest, {})
        self.assertEqual(len(empty["needed"]), 8)
        parts = dict(self.parts)
        del parts["legacy", "delivery"]
        missing = self.inspect(self.manifest, parts)
        self.assertEqual(missing["native_replay"], {"current": True, "legacy": None})
        self.assertEqual(
            missing["needed"], [{"profile": "legacy", "component": "delivery", "reason": "missing"}]
        )
        new = handoff.redeliver(*self.source, missing, "legacy", "delivery")
        self.assertEqual(new, self.parts["legacy", "delivery"])
        parts["legacy", "delivery"] = new
        self.assertTrue(self.inspect(self.manifest, parts)["ready"])
        with self.assertRaises(WorkflowInputError):
            handoff.redeliver(*self.source, missing, "current", "policy")
        new["packs"].clear()
        self.assertTrue(self.source[1]["packs"]["b"]["cases"])

    def test_inconsistent_complete_group_fails_native_replay(self):
        expected = deepcopy(self.manifest)
        parts = deepcopy(self.parts)
        parts["current", "qualification"]["decision"] = "candidate_mismatch"
        expected["profiles"]["current"]["components"]["qualification"] = fingerprint(
            parts["current", "qualification"]
        )
        result = self.inspect(expected, parts)
        self.assertFalse(result["ready"])
        self.assertFalse(result["needed"])
        self.assertFalse(result["native_replay"]["current"])
        expected = deepcopy(self.manifest)
        expected["profiles"]["current"]["consumers"] = ["a"]
        self.assertFalse(self.inspect(expected, self.parts)["native_replay"]["current"])

    def test_duplicate_foreign_and_invalid_manifest_fail_before_files_are_read(self):
        def no_read(_):
            self.fail("invalid input should be refused before an individual component is read")

        for rows in (
            [("current", "policy", 1), ("current", "policy", 2)],
            [("extra", "policy", 1)],
            [("current", "unlisted", 1)],
        ):
            with self.assertRaises(WorkflowInputError):
                handoff.audit(self.manifest, rows, no_read)
        bad = deepcopy(self.manifest)
        bad["profiles"]["legacy"]["consumers"] = ["a"]
        with self.assertRaises(WorkflowInputError):
            handoff.audit(bad, [], no_read)
        bad = deepcopy(self.manifest)
        bad["profiles"]["legacy"]["components"]["roster"] = "none"
        with self.assertRaises(WorkflowInputError):
            handoff.audit(bad, [], no_read)

        def unreadable(_):
            raise JsonInputError("Invalid sample")

        report = handoff.audit(self.manifest, [("current", "policy", None)], unreadable)
        self.assertIn({"profile": "current", "component": "policy", "reason": "unreadable"}, report["needed"])

    def test_forged_repair_and_foreign_scope_refused(self):
        parts = dict(self.parts)
        del parts["current", "policy"]
        report = self.inspect(self.manifest, parts)
        for change in (
            {"needed": []},
            {"ready": True},
            {"manifest_digest": "0" * 64},
            {"native_replay": {"legacy": True, "current": True}},
        ):
            with self.assertRaises(WorkflowInputError):
                handoff.redeliver(*self.source, dict(report, **change), "current", "policy")
        with self.assertRaises(WorkflowInputError):
            handoff.manifest(*self.source[:-1], dict(self.source[-1], profiles={"legacy": ["b"]}))
        with self.assertRaises(WorkflowInputError):
            handoff.redeliver(*self.source, report, "unlisted", "policy")

    def test_cli_recipient_restore_distinguishes_absent_and_unreadable_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sender = root / "source"
            recv = root / "recipient"
            sender.mkdir()
            recv.mkdir()

            def write(path, obj):
                path.write_text(json.dumps(obj), encoding="utf-8")

            def cli(cwd, code, *args):
                p = subprocess.run(
                    [sys.executable, "-m", "constitutional_agent_testbench", *map(str, args)],
                    cwd=cwd,
                    env={**os.environ, "PYTHONPATH": str(Path(handoff.__file__).resolve().parents[1])},
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(p.returncode, code, p.stderr)
                return json.loads(p.stderr if code == 2 else p.stdout)

            sources = [sender / n for n in ("roster", "delivery", "catalog", "request", "plan")]
            for path, value in zip(sources, self.source, strict=True):
                write(path, value)
            m = recv / "manifest"
            cli(sender, 0, "profile-manifest", *sources, "--output", m)
            items = []
            for (name, k), v in self.parts.items():
                path = recv / (name + "-" + k)
                write(path, v)
                items.extend(["--item", name, k, path])
            accepted = cli(recv, 0, "handoff-audit", m, *items, "--strict-exit")
            broken = recv / "legacy-delivery"
            broken.write_text("{", encoding="utf-8")
            audit = recv / "audit"
            cli(recv, 1, "handoff-audit", m, *items, "--strict-exit", "--output", audit)
            self.assertEqual(
                json.loads(audit.read_bytes())["needed"],
                [{"component": "delivery", "profile": "legacy", "reason": "unreadable"}],
            )
            cli(
                sender,
                2,
                "handoff-redeliver",
                *sources,
                audit,
                "--profile",
                "current",
                "--component",
                "delivery",
                "--output",
                broken,
            )
            self.assertEqual(broken.read_text(), "{")
            cli(
                sender,
                0,
                "handoff-redeliver",
                *sources,
                audit,
                "--profile",
                "legacy",
                "--component",
                "delivery",
                "--output",
                broken,
            )
            self.assertEqual(accepted, cli(recv, 0, "handoff-audit", m, *items, "--strict-exit"))
            cli(recv, 2, "handoff-audit", m, *items, "--output", broken)
            cli(recv, 2, "handoff-audit", m, *items, *items[:4])
            cli(
                recv,
                2,
                "handoff-audit",
                m,
                "--item",
                "legacy",
                "policy",
                "-",
                "--item",
                "legacy",
                "roster",
                "-",
            )

    def test_locate_backups_uses_independent_fingerprints_and_replays_native_groups(self):
        copies = [(f"b{i}", v) for i, v in enumerate(self.parts.values())]
        copies.extend([("a0", copies[0][1]), ("other", self.source[2])])
        expected = {fingerprint(val): label for label, val in sorted(copies, reverse=True)}
        seen = []
        def load(value):
            seen.append(value)
            return value
        report = handoff.locate(self.manifest, copies, load)
        self.assertEqual(len(seen), len(copies))
        self.assertEqual(report["audit"], self.inspect(self.manifest, self.parts))
        self.assertTrue(report["ready"])
        self.assertEqual(report["copies"]["other"], "unmatched")
        for (name, key), part in self.parts.items():
            self.assertEqual(report["locations"][name][key], expected[fingerprint(part)])
            self.assertEqual(handoff.recover(self.manifest, copies, load, name, key), part)
        self.assertEqual(report, handoff.locate(self.manifest, list(reversed(copies)), load))

    def test_partial_inventory_can_be_redelivered_from_the_prior_source(self):
        copies = [(f"id{i}", v) for i, (slot, v) in enumerate(self.parts.items())
                  if slot != ("legacy", "delivery")]
        def load(v):
            if v is None:
                raise JsonInputError("Malformed copy.")
            return v
        copies.append(("bad", None))
        report = handoff.locate(self.manifest, copies, load)
        self.assertIsNone(report["locations"]["legacy"]["delivery"])
        self.assertFalse(report["ready"])
        self.assertEqual(report["copies"]["bad"], "unreadable")
        self.assertEqual(report["audit"]["native_replay"], {"current": True, "legacy": None})
        with self.assertRaises(WorkflowInputError):
            handoff.recover(self.manifest, copies, load, "legacy", "delivery")
        delivered = handoff.redeliver(*self.source, report["audit"], "legacy", "delivery")
        self.assertTrue(handoff.locate(self.manifest, [*copies, ("restored", delivered)], load)["ready"])

    def test_bounded_inventory_validates_ids_before_read_and_distinguishes_native_failure(self):
        def no_read(_):
            self.fail("Invalid inventory should fail before reading backup files.")
        for rows in ([("a", 1), ("a", 2)], [("../label", 1)], [(f"b{i}", i) for i in range(129)]):
            with self.assertRaises(WorkflowInputError):
                handoff.locate(self.manifest, rows, no_read)
        with self.assertRaises(WorkflowInputError):
            handoff.recover(self.manifest, [], no_read, "unknown", "roster")
        empty = handoff.locate(self.manifest, [(f"b{i}", {}) for i in range(128)], lambda x: x)
        self.assertEqual(len(empty["audit"]["needed"]), 8)
        self.assertFalse(empty["ready"])
        wrong = deepcopy(self.manifest)
        wrong["profiles"]["current"]["consumers"] = ["a"]
        rows = [(f"b{i}", v) for i, v in enumerate(self.parts.values())]
        result = handoff.locate(wrong, rows, lambda x: x)
        self.assertFalse(result["ready"])
        self.assertEqual(result["audit"]["needed"], [])
        self.assertFalse(result["audit"]["native_replay"]["current"])

    def test_cli_inventory_safe_output_and_single_input_stream(self):
        with tempfile.TemporaryDirectory() as temp:
            m = Path(temp) / "manifest"
            part = Path(temp) / "copy"
            m.write_text(json.dumps(self.manifest))
            part.write_text(json.dumps(self.parts["current", "delivery"]))
            base = [sys.executable, "-m", "constitutional_agent_testbench"]
            select = ["--profile", "current", "--component", "delivery"]
            env = {**os.environ, "PYTHONPATH": str(Path(handoff.__file__).resolve().parents[1])}
            def cli(code, *args, data=""):
                result = subprocess.run([*base, *map(str, args)], capture_output=True, text=True,
                                        input=data, cwd=temp, env=env)
                self.assertEqual(result.returncode, code, result.stderr)
                return json.loads(result.stderr if code == 2 else result.stdout)
            backup = part.read_bytes()
            cli(2, "handoff-recover", m, "--copy", "part", part, *select, "--output", part)
            self.assertEqual(part.read_bytes(), backup)
            self.assertEqual(cli(0, "handoff-recover", m, "--copy", "c", "-", *select,
                                 data=backup.decode()), self.parts["current", "delivery"])
            cli(2, "handoff-locate", "-", "--copy", "c", "-")
            cli(2, "handoff-recover", m, "--copy", "a", "-", "--copy", "b", "-", *select)
            self.assertEqual(cli(1, "handoff-locate", m, "--strict-exit")["locations"]["current"]["delivery"],
                             None)
