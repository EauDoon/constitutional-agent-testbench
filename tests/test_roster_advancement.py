"""Reviewed release-owner remediation using the shipped synthetic approval history."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from constitutional_agent_testbench import advancement, joint, lineage, qualification
from constitutional_agent_testbench.workflow import WorkflowInputError

ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


class AdvancementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory) / "native"
            subprocess.run([sys.executable, str(ROOT / "scripts/lineage_example.py"), str(d)], check=True)

            def read(name):
                return json.loads((d / (name + ".json")).read_text(encoding="utf-8"))

            start = [read(n) for n in ("a-pin", "a-run", "origin")]
            a = lineage.start(*start)

            def append(prior, endpoint, tag):
                return lineage.append(
                    prior,
                    read(endpoint + "-pin"),
                    read(endpoint + "-run"),
                    *[read(tag + "-" + part) for part in ("intent", "review", "contract")],
                )

            b = append(a, "b", "ab")
            c = append(b, "c", "bc")
            s = append(a, "c", "ac")
            cls.archives = {"a": a, "b": b, "c": c, "shortcut": s}
            cls.selections = {}
            packs, pins = {}, {}
            for name, archive in cls.archives.items():
                end = archive["hops"][-1] if archive["hops"] else archive["origin"]
                selected = lineage.select(
                    *start, [h["review"] for h in archive["hops"]], end["pin"], end["state"], end["contract"]
                )
                cls.selections[name] = selected
                packs[name] = qualification.build(archive, selected)
                pins[name] = qualification.pin(archive, selected)
        cls.packs, cls.pins = packs, pins
        cls.roster = joint.assemble("joint-roster", {n: pins[n] for n in "abc"})
        cls.target = joint.assemble("joint-roster", {"a": pins["a"], "b": pins["c"], "c": pins["c"]})
        cls.delivery = joint.assemble("joint-delivery", {n: packs[n] for n in "abc"})
        cls.proof = advancement.proof(c, cls.selections["b"], cls.selections["c"])
        cls.evidence = advancement.evidence({"b": cls.proof})
        cls.policy = json.loads((ROOT / "examples/release-approval/policy-after.json").read_text())
        cls.narrow = json.loads((ROOT / "examples/release-approval/policy-before.json").read_text())

    def args(self, policy=None):
        return (
            self.roster,
            self.delivery,
            self.policy if policy is None else policy,
            self.target,
            self.evidence,
        )

    def test_full_membership_repair_and_independent_route_oracle(self):
        report = advancement.review(*self.args())
        self.assertEqual(
            (report["before"]["decision"], report["after"]["decision"]),
            ("conflicting_obligations", "qualified"),
        )
        self.assertEqual(len(report["before"]["conflicts"]), 3)
        self.assertTrue(report["ready"])
        self.assertEqual(report["changes"]["b"]["appended_reviews"], [self.selections["c"]["reviews"][1]])
        self.assertEqual(report["changes"]["b"]["previous_hops"], 1)
        self.assertEqual(report["changes"]["b"]["successor_hops"], 2)
        updated = advancement.apply(*self.args(), report)
        self.assertEqual(set(updated["packs"]), set("abc"))
        self.assertEqual(updated["packs"], {"a": self.packs["a"], "b": self.packs["c"], "c": self.packs["c"]})
        for pack in updated["packs"].values():
            for case in pack["cases"]:
                self.assertEqual(case["expected_passed"], not bool(case["response"]["queued_actions"]))
                self.assertEqual(case["expected_reasons"], {"status-approved": "RULE_SATISFIED"})
        self.assertEqual(digest(updated), report["successor_delivery"])
        self.assertEqual(digest(self.delivery), report["previous_delivery"])
        self.assertTrue(joint.qualify(self.target, updated, self.policy)["qualifies"])
        self.assertFalse(joint.qualify(self.roster, self.delivery, self.policy)["qualifies"])
        updated["packs"]["a"]["cases"].clear()
        self.assertEqual(len(self.delivery["packs"]["a"]["cases"]), 2)

    def test_valid_shortcut_is_not_a_successor_of_the_selected_predecessor(self):
        s = self.selections
        self.assertEqual(s["c"]["destination"], s["shortcut"]["destination"])
        self.assertTrue(lineage.check(self.archives["shortcut"], s["shortcut"])["verified"])
        with self.assertRaises(WorkflowInputError):
            advancement.proof(self.archives["shortcut"], s["b"], s["shortcut"])
        rootproof = advancement.proof(self.archives["shortcut"], s["a"], s["shortcut"])
        with self.assertRaisesRegex(WorkflowInputError, "predecessor"):
            advancement.review(
                self.roster, self.delivery, self.policy, self.target, advancement.evidence({"b": rootproof})
            )
        alternate = deepcopy(self.target)
        alternate["pins"]["b"] = self.pins["shortcut"]
        with self.assertRaisesRegex(WorkflowInputError, "successor"):
            advancement.review(self.roster, self.delivery, self.policy, alternate, self.evidence)
        with self.assertRaises(WorkflowInputError):
            advancement.proof(self.archives["b"], s["b"], s["b"])

    def test_membership_and_exact_changed_member_proofs(self):
        for target in (
            {"a": self.pins["a"], "c": self.pins["c"]},
            {"a": self.pins["a"], "renamed": self.pins["c"], "c": self.pins["c"]},
        ):
            with self.assertRaises(WorkflowInputError):
                advancement.review(
                    self.roster,
                    self.delivery,
                    self.policy,
                    {"roster_version": "1.0", "pins": target},
                    self.evidence,
                )
        for rows in ({}, {"b": self.proof, "a": self.proof}, {"a": self.proof}):
            bad = {"advancement_evidence_version": "1.0", "proofs": rows}
            with self.assertRaises(WorkflowInputError):
                advancement.review(self.roster, self.delivery, self.policy, self.target, bad)
        with self.assertRaises(WorkflowInputError):
            advancement.review(self.roster, self.delivery, self.policy, self.roster, self.evidence)

    def test_batch_two_independent_advances_are_all_or_nothing(self):
        a_to_c = advancement.proof(self.archives["c"], self.selections["a"], self.selections["c"])
        both = advancement.evidence({"b": self.proof, "a": a_to_c})
        target = joint.assemble("joint-roster", {n: self.pins["c"] for n in "abc"})
        args = self.roster, self.delivery, self.policy, target, both
        report = advancement.review(*args)
        self.assertEqual(set(report["changes"]), {"a", "b"})
        self.assertTrue(report["ready"])
        self.assertEqual(set(advancement.apply(*args, report)["packs"]), set("abc"))
        invalid = deepcopy(both)
        invalid["proofs"]["b"]["archive"]["hops"][-1]["review"]["operator"] = "a"
        with self.assertRaises(WorkflowInputError):
            advancement.apply(*args[:-1], invalid, report)
        self.assertEqual(digest(self.delivery), report["previous_delivery"])

    def test_same_target_can_still_block_a_candidate_with_detailed_cases(self):
        report = advancement.review(*self.args(self.narrow))
        self.assertFalse(report["ready"])
        self.assertEqual(report["after"]["decision"], "candidate_mismatch")
        self.assertFalse(report["after"]["conflicts"])
        self.assertEqual([row["matching_cases"] for row in report["after"]["consumers"].values()], [0, 0, 0])
        self.assertTrue(all(len(row["mismatches"]) == 2 for row in report["after"]["consumers"].values()))
        with self.assertRaisesRegex(WorkflowInputError, "must qualify"):
            advancement.apply(*self.args(self.narrow), report)
        with self.assertRaisesRegex(WorkflowInputError, "differs from replay"):
            advancement.apply(*self.args(), report)

    def test_evidence_receipts_and_preview_are_replayed(self):
        report = advancement.review(*self.args())
        for key in ("previous_delivery", "successor_delivery", "evidence_digest", "candidate_policy"):
            with self.assertRaises(WorkflowInputError):
                advancement.apply(*self.args(), dict(report, **{key: "0" * 64}))
        with self.assertRaises(WorkflowInputError):
            advancement.apply(*self.args(), dict(report, ready=1))
        forged = deepcopy(self.evidence)
        forged["proofs"]["b"]["previous"]["destination"]["checkpoint"] = "0" * 64
        with self.assertRaises(WorkflowInputError):
            advancement.review(*self.args()[:-1], forged)
        with self.assertRaises(WorkflowInputError):
            advancement.evidence({"b": {"advancement_proof_version": "2.0"}})

    def test_unchanged_holdout_blocks_otherwise_valid_advance(self):
        roster = joint.assemble("joint-roster", {**self.roster["pins"], "holdout": self.pins["b"]})
        target = joint.assemble("joint-roster", {**self.target["pins"], "holdout": self.pins["b"]})
        delivery = joint.assemble("joint-delivery", {**self.delivery["packs"], "holdout": self.packs["b"]})
        args = roster, delivery, self.policy, target, self.evidence
        report = advancement.review(*args)
        self.assertFalse(report["ready"])
        self.assertEqual(report["after"]["decision"], "conflicting_obligations")
        self.assertEqual(report["after"]["consumers"]["b"]["matching_cases"], 2)
        self.assertEqual(report["after"]["consumers"]["holdout"]["matching_cases"], 0)
        with self.assertRaises(WorkflowInputError):
            advancement.apply(*args, report)

    def test_cli_recovery_and_blocked_output_preservation(self):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder)

            def put(name, value):
                dest = d / name
                dest.write_text(json.dumps(value), encoding="utf-8")
                return dest

            def cli(code, *args):
                r = subprocess.run(
                    [sys.executable, "-m", "constitutional_agent_testbench", *map(str, args)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r.returncode, code, r.stderr)
                return json.loads(r.stderr if code == 2 else r.stdout)

            archive = put("archive", self.archives["c"])
            old, new = put("old", self.selections["b"]), put("new", self.selections["c"])
            proof, evidence = d / "proof", d / "evidence"
            cli(0, "joint-advance-proof", archive, old, new, "--output", proof)
            cli(0, "joint-advance-evidence", "--member", "b", proof, "--output", evidence)
            args = [
                put("roster", self.roster),
                put("delivery", self.delivery),
                put("policy", self.policy),
                put("target", self.target),
                evidence,
            ]
            report = d / "report"
            cli(0, "joint-advance-review", *args, "--strict-exit", "--output", report)
            result = d / "new-delivery"
            cli(0, "joint-advance-apply", *args, report, "--output", result)
            expected = result.read_bytes()
            cli(0, "joint-qualify", args[3], result, args[2], "--strict-exit")
            negative = put("narrow", self.narrow)
            other = [args[0], args[1], negative, args[3], args[4]]
            refused = d / "refused"
            cli(1, "joint-advance-review", *other, "--strict-exit", "--output", refused)
            cli(2, "joint-advance-apply", *other, refused, "--output", result)
            self.assertEqual(result.read_bytes(), expected)
            cli(2, "joint-advance-apply", *args, report, "--output", args[1])
            forged = put("modified", dict(json.loads(report.read_bytes()), ready=False))
            cli(2, "joint-advance-apply", *args, forged, "--output", d / "missing")
            self.assertFalse((d / "missing").exists())
            cli(0, "joint-advance-apply", *args, report, "--output", d / "restored")
            self.assertEqual((d / "restored").read_bytes(), expected)
