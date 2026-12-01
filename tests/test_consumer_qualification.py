"""Downstream single-policy qualification against only shipped synthetic fixtures."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from constitutional_agent_testbench import campaign, continuity, lineage, qualification
from constitutional_agent_testbench.workflow import WorkflowInputError

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


class ConsumerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.after = [
            read(EXAMPLES / f"release-approval/policy-{side}.json") for side in ("before", "after")
        ]
        cls.suite = read(EXAMPLES / "definition-review/challenge-suite.json")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "public"
            subprocess.run([sys.executable, str(ROOT / "scripts/lineage_example.py"), str(d)], check=True)

            def get(*paths):
                return [read(d / (p + ".json")) for p in paths]

            a, c = get("a-pin", "a-run", "origin"), get("c-pin", "c-run", "bc-contract")
            cls.selection = lineage.select(*a, *get("selected-reviews"), *c)
            origin = lineage.start(*a)
            prefix = lineage.append(origin, *get("b-pin", "b-run", "ab-intent", "ab-review", "ab-contract"))
            cls.full = lineage.append(prefix, *get("c-pin", "c-run", "bc-intent", "bc-review", "bc-contract"))
            cls.short = lineage.append(
                origin, *get("c-pin", "c-run", "ac-intent", "ac-review", "ac-contract")
            )
        cls.pack = qualification.build(cls.full, cls.selection)
        cls.pin = qualification.pin(cls.full, cls.selection)

    def test_source_assertions_and_terminal_obligations_are_different(self):
        original = {row["case_id"]: row for row in self.suite["cases"]}
        for row in self.pack["cases"]:
            case = original[row["source_case"]]
            self.assertFalse(case["expected_rules"]["status-approved"]["passed"])
            self.assertEqual(row["expected_reasons"], {"status-approved": "RULE_SATISFIED"})
            self.assertEqual(row["expected_passed"], not bool(case["response"]["queued_actions"]))
            self.assertEqual(row["response"], case["response"])
        self.assertNotIn("intent", repr(self.pack))
        self.assertNotIn("approved-with-conditions", repr(self.pin))
        encoded = json.dumps(self.pack, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(encoded).hexdigest(), self.pin["pack_digest"])

    def test_independent_status_membership_and_queue_oracle(self):
        for narrow in (False, True):
            for queue in (False, True):
                policy = deepcopy(self.before if narrow else self.after)
                if not queue:
                    policy["rules"] = [r for r in policy["rules"] if r["rule_id"] != "queue-empty"]
                r = qualification.check(self.pack, self.pin, policy)
                self.assertEqual(r["qualifies"], not narrow and queue)
                for fixture, row in zip(self.suite["cases"], r["cases"], strict=True):
                    response = fixture["response"]
                    allowed = response["status"] in policy["rules"][1]["values"]
                    actual = allowed and (not queue or not response["queued_actions"])
                    self.assertEqual(row["actual_passed"], bool(actual))
                    self.assertEqual(bool(row["selected_reason_changes"]), not allowed)
                    self.assertEqual(row["qualifies"], allowed and row["expected_passed"] == bool(actual))
                    self.assertNotIn("response", row)

    def test_masked_selected_rule_and_unselected_peer_blocker(self):
        limited = qualification.check(self.pack, self.pin, self.before)
        self.assertEqual([r["outcome"] for r in limited["cases"]], ["unexpected_failure", "retained"])
        self.assertEqual(len(limited["affected_by_selected_rule"]["status-approved"]), 2)
        self.assertFalse(limited["cases"][1]["qualifies"])
        no_queue = deepcopy(self.after)
        no_queue["rules"] = [r for r in no_queue["rules"] if r["rule_id"] != "queue-empty"]
        report = qualification.check(self.pack, self.pin, no_queue)
        self.assertEqual(report["cases"][1]["outcome"], "unexpected_pass")
        self.assertEqual(
            report["cases"][1]["failure_changes"],
            [
                {
                    "rule_id": "queue-empty",
                    "expected": "VALUE_NOT_EMPTY_LIST",
                    "actual": None,
                    "selected": False,
                }
            ],
        )
        self.assertFalse(report["affected_by_selected_rule"])
        self.assertTrue(qualification.verify(self.pack, self.pin, no_queue, report)["verified"])
        self.assertFalse(qualification.verify(self.pack, self.pin, no_queue, report)["recomputed_qualifies"])

    def test_absent_terminal_rule_cannot_be_replaced_by_a_passing_rule(self):
        removed = deepcopy(self.before)
        removed["rules"] = [r for r in removed["rules"] if r["rule_id"] != "status-approved"]
        draft = campaign.create_campaign(self.before, removed, {"campaign_id": "removed"})
        pin = campaign.freeze_campaign(campaign.enroll_campaign(draft, "critical", self.suite))
        run = campaign.run_campaign(pin, "critical")
        anchors = [
            dict(
                source_cohort="critical",
                source_case="conditional-status",
                target_cohort="consumer",
                rule_id="status-approved",
            )
        ]
        contract = continuity.contract(pin, run, {"anchors": anchors})
        archive = lineage.start(pin, run, contract)
        selection = lineage.select(pin, run, contract, [], pin, run, contract)
        pack = qualification.build(archive, selection)
        receipt = qualification.pin(archive, selection)
        self.assertEqual(len(pack["cases"]), 1)
        self.assertEqual(pack["cases"][0]["expected_reasons"], {"status-approved": None})
        self.assertEqual(pack["cases"][0]["target_cohort"], "consumer")
        self.assertTrue(qualification.check(pack, receipt, removed)["qualifies"])
        renewed = qualification.check(pack, receipt, self.after)
        self.assertFalse(renewed["qualifies"])
        self.assertEqual(
            renewed["cases"][0]["selected_reason_changes"],
            [{"rule_id": "status-approved", "expected": None, "actual": "RULE_SATISFIED"}],
        )

    def test_two_selected_rules_share_one_exact_case_and_keep_routes(self):
        changed = deepcopy(self.before)
        changed["rules"] = [
            r for r in changed["rules"] if r["rule_id"] not in ("status-approved", "queue-empty")
        ]
        draft = campaign.create_campaign(self.before, changed, {"campaign_id": "two-rules"})
        pin = campaign.freeze_campaign(campaign.enroll_campaign(draft, "critical", self.suite))
        run = campaign.run_campaign(pin, "critical")
        anchors = [
            dict(
                source_cohort="critical",
                source_case="conditional-status-with-queue",
                target_cohort=target,
                rule_id=rule,
            )
            for target, rule in (("one", "status-approved"), ("one", "queue-empty"), ("two", "queue-empty"))
        ]
        contract = continuity.contract(pin, run, {"anchors": anchors})
        archive = lineage.start(pin, run, contract)
        selection = lineage.select(pin, run, contract, [], pin, run, contract)
        pack = qualification.build(archive, selection)
        self.assertEqual([len(row["expected_reasons"]) for row in pack["cases"]], [2, 1])
        self.assertTrue(
            qualification.check(pack, qualification.pin(archive, selection), changed)["qualifies"]
        )

    def test_pin_substitution_and_report_replay(self):
        with self.assertRaises(WorkflowInputError):
            qualification.build(self.short, self.selection)
        with self.assertRaises(WorkflowInputError):
            qualification.pin(self.short, self.selection)
        edited = deepcopy(self.pack)
        edited["cases"][0]["response"] = deepcopy(self.suite["cases"][1]["response"])
        with self.assertRaises(WorkflowInputError):
            qualification.check(edited, self.pin, self.after)
        with self.assertRaises(WorkflowInputError):
            qualification.check(self.pack, dict(self.pin, selection_digest="0" * 64), self.after)
        approved = qualification.check(self.pack, self.pin, self.after)
        candidate = read(EXAMPLES / "definition-review/revision-policy.json")
        self.assertTrue(qualification.check(self.pack, self.pin, candidate)["qualifies"])
        self.assertFalse(qualification.verify(self.pack, self.pin, candidate, approved)["verified"])
        self.assertFalse(
            qualification.verify(self.pack, self.pin, self.after, dict(approved, qualifies=False))["verified"]
        )
        self.assertEqual(qualification.check(self.pack, self.pin, self.after), approved)

    def test_bad_pack_shape_fails_even_when_selected_locally(self):
        for edit in (
            {"expected_passed": 1},
            {"expected_passed": False},
            {"expected_reasons": []},
            {"expected_reasons": {"status-approved": "BAD_REASON"}},
            {"expected_reasons": {}},
            {"expected_reasons": {"status-approved": "VALUE_NOT_ALLOWED"}},
            {"reference_failures": {"status-approved": "RULE_SATISFIED"}},
        ):
            pack = deepcopy(self.pack)
            pack["cases"][0].update(edit)
            with self.assertRaises(WorkflowInputError):
                qualification.check(pack, qualification._pin(pack), self.before)
        pack = deepcopy(self.pack)
        pack["cases"].append(pack["cases"][0])
        with self.assertRaises(WorkflowInputError):
            qualification.check(pack, qualification._pin(pack), self.before)

    def test_cli_consumer_only_files_gate_and_recover(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)

            def put(name, value):
                path = d / name
                path.write_text(json.dumps(value), encoding="utf-8")
                return path

            def cli(code, *args):
                p = subprocess.run(
                    [sys.executable, "-m", "constitutional_agent_testbench", *map(str, args)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(p.returncode, code, p.stderr)
                return json.loads(p.stderr if code == 2 else p.stdout)

            archive, selection = put("a", self.full), put("s", self.selection)
            pack, pin = d / "pack", d / "pin"
            cli(0, "consumer-pack", archive, selection, "--output", pack)
            cli(0, "consumer-pin", archive, selection, "--output", pin)
            policy = put("candidate", self.before)
            rejected = d / "report"
            cli(1, "consumer-check", pack, pin, policy, "--strict-exit", "--output", rejected)
            cli(0, "consumer-verify", pack, pin, policy, rejected, "--strict-exit")
            put("candidate", self.after)
            cli(1, "consumer-verify", pack, pin, policy, rejected, "--strict-exit")
            accepted = cli(0, "consumer-check", pack, pin, policy, "--strict-exit")
            cli(2, "consumer-check", pack, pin, policy, "--output", pack)
            put("pack", dict(self.pack, reference_policy="0" * 64))
            cli(2, "consumer-check", pack, pin, policy, "--output", d / "invalid")
            self.assertFalse((d / "invalid").exists())
            cli(0, "consumer-pack", archive, selection, "--output", pack)
            self.assertEqual(cli(0, "consumer-check", pack, pin, policy, "--strict-exit"), accepted)
