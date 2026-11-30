"""Definition evidence when ordinary fixture comparisons are silent."""
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from constitutional_agent_testbench import campaign as c
from constitutional_agent_testbench import impact as i
from constitutional_agent_testbench.workflow import WorkflowInputError


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(path):
    return json.loads((EXAMPLES / path).read_text(encoding="utf-8"))


def freeze(old, new, suite):
    draft = c.create_campaign(old, new, {"campaign_id": "acceptance"})
    return c.freeze_campaign(c.enroll_campaign(draft, "initial", suite))


class CampaignImpactTests(unittest.TestCase):
    def setUp(self):
        self.before = load("release-approval/policy-before.json")
        self.after = load("release-approval/policy-after.json")
        self.initial = load("definition-review/initial-suite.json")
        self.challenge = load("definition-review/challenge-suite.json")
        self.plan = freeze(self.before, self.after, self.initial)
        self.ran = c.run_campaign(self.plan, "initial")

    def test_distinguishes_fixture_gate_from_definition_evidence(self):
        self.assertTrue(c.close_campaign(self.ran)["ready"])
        self.assertFalse(i.close_impact(self.ran)["ready"])
        report = i.campaign_impact(self.ran)
        self.assertEqual(report["unwitnessed_rules"], ["status-approved"])
        self.assertEqual(report["rules"][0]["fields"], ["values"])
        self.assertNotIn("approved-with-conditions", json.dumps(report))
        self.assertEqual(report["rules"][0]["applicable_case_count"], 2)
        self.assertEqual(i.campaign_impact(self.plan)["pending_cohorts"], ["initial"])

    def test_preview_extension_review_and_independent_replay(self):
        self.assertFalse(i.preview_campaign(self.ran, "redundant", self.initial)["adds_witness"])
        preview = i.preview_campaign(self.ran, "challenge", self.challenge)
        self.assertEqual(preview["newly_witnessed_rules"], ["status-approved"])
        expanded = i.extend_campaign(self.ran, "challenge", self.challenge)
        self.assertEqual(preview["proposed_digest"], expanded["plan_digest"])
        self.assertEqual(expanded["runs"], self.ran["runs"])
        self.assertEqual(i.campaign_impact(expanded)["pending_cohorts"], ["challenge"])
        state = c.run_campaign(expanded, "challenge")
        impact = i.campaign_impact(state)
        self.assertTrue(impact["covered"])
        self.assertEqual([r["case_verdict_changed"] for r in impact["rules"][0]["witnesses"]], [True, False])
        self.assertFalse(i.close_impact(state)["ready"])
        for row in c.campaign_findings(state)["findings"]:
            state = c.review_campaign(state, {"reviewer": "owner", "finding_id": row["id"], "disposition": "accept",
                                             "rationale": "Expected fixture migration", "previous": None})
        report = i.close_impact(state)
        self.assertTrue(report["ready"])
        self.assertTrue(i.verify_impact(expanded, state, report)["verified"])
        self.assertFalse(i.verify_impact(self.plan, state, report)["verified"])
        self.assertFalse(i.verify_impact(expanded, state, dict(report, ready=False))["verified"])
        next_plan = i.extend_campaign(state, "more", self.initial)
        self.assertEqual(next_plan["reviews"], {})
        self.assertEqual(next_plan["runs"], state["runs"])
        self.assertTrue(state["reviews"])

    def test_rejects_invalid_extensions_and_checkpoint_substitution(self):
        original = deepcopy(self.ran)
        for name in ("initial", "../hidden"):
            with self.assertRaises(WorkflowInputError):
                i.extend_campaign(self.ran, name, self.challenge)
        tampered = dict(self.ran, runs={"initial": "f"*64})
        for call in (lambda: i.campaign_impact(tampered), lambda: i.extend_campaign(tampered, "x", self.challenge),
                     lambda: i.close_impact(tampered)):
            with self.assertRaises(WorkflowInputError):
                call()
        self.assertEqual(self.ran, original)

    def test_added_and_removed_require_an_observed_rejection(self):
        updated = deepcopy(self.before)
        updated["rules"][0]["rule_id"] = "replacement-summary"
        ran = c.run_campaign(freeze(self.before, updated, self.initial), "initial")
        rows = {r["rule_id"]: r for r in i.campaign_impact(ran)["rules"]}
        self.assertEqual(rows["replacement-summary"]["change"], "added")
        self.assertEqual(rows["summary-present"]["change"], "removed")
        for row in rows.values():
            self.assertEqual(row["witness_count"], 1)
            self.assertEqual(row["witnesses"][0]["case_id"], "missing-summary")
        passing = dict(self.initial, cases=self.initial["cases"][:1])
        ran = c.run_campaign(freeze(self.before, updated, passing), "initial")
        self.assertEqual(i.campaign_impact(ran)["unwitnessed_rules"], sorted(rows))

    def test_equivalent_reordering_and_reported_presentation(self):
        old = deepcopy(self.after)
        new = deepcopy(old)
        new["rules"][1]["values"].reverse()
        new["rules"].reverse()
        ran = c.run_campaign(freeze(old, new, self.initial), "initial")
        report = i.campaign_impact(ran)
        self.assertEqual(report["representation_only"], ["status-approved"])
        self.assertTrue(report["shared_rule_order_changed"])
        self.assertEqual(report["rules"], [])
        self.assertTrue(report["covered"])

    def test_inactive_guard_and_finite_witness_sample(self):
        old = {"schema_version": "1.2", "policy_id": "measure", "rules": [
            {"rule_id": "cap", "path": "amount", "kind": "range", "maximum": 2,
             "when": [{"path": "kind", "values": ["review"]}]}]}
        new = deepcopy(old)
        new["rules"][0]["maximum"] = 3
        frozen = freeze(old, new, {"suite_version": "1.0", "cases": [
            {"case_id": "skipped", "response": {"kind": "ignore"}, "expected_passed": True}]})
        state = c.run_campaign(frozen, "initial")
        self.assertEqual(i.campaign_impact(state)["rules"][0]["applicable_case_count"], 0)
        suite = {"suite_version": "1.0", "cases": [
            {"case_id": f"boundary-{n}", "response": {"kind": "review", "amount": 3}, "expected_passed": False}
            for n in range(12)]}
        rows = i.preview_campaign(state, "boundaries", suite)["new_witnesses"]
        self.assertEqual(rows[0]["witness_count"], 12)
        self.assertEqual(len(rows[0]["witnesses"]), 8)

    def test_equivalent_condition_edits_can_leave_an_unclosable_gap(self):
        before = deepcopy(self.before)
        before["schema_version"] = "1.2"
        before["rules"][1]["when"] = [{"path": "a", "values": [1]}, {"path": "b", "values": [2]}]
        after = deepcopy(before)
        after["rules"][1]["when"].reverse()
        state = c.run_campaign(freeze(before, after, self.initial), "initial")
        self.assertFalse(i.close_impact(state)["ready"])
        self.assertEqual(i.campaign_impact(state)["unwitnessed_rules"], ["status-approved"])

    def test_module_cli_frozen_plan_to_verified_definition_closeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(name, obj):
                path = root / name
                path.write_text(json.dumps(obj), encoding="utf-8")
                return path

            def run(expected, *args):
                process = subprocess.run([sys.executable, "-m", "constitutional_agent_testbench", *map(str, args)],
                                         capture_output=True, encoding="utf-8", check=False)
                self.assertEqual(process.returncode, expected, process.stderr)
                return json.loads(process.stderr if expected == 2 else process.stdout)

            ran = write("ran", self.ran)
            cohort = write("cohort", "supplemental")
            suite = write("suite", self.challenge)
            expanded, checkpoint = root / "expanded", root / "checkpoint"
            run(1, "campaign-impact", ran, "--strict-exit")
            run(1, "campaign-preview", ran, cohort, write("repeated", self.initial), "--strict-exit")
            preview = run(0, "campaign-preview", ran, cohort, suite, "--strict-exit")
            run(2, "campaign-extend", ran, cohort, suite, "--output", ran)
            run(0, "campaign-extend", ran, cohort, suite, "--output", expanded)
            run(0, "campaign-run", expanded, cohort, "--output", checkpoint)
            self.assertEqual(run(0, "campaign-impact", checkpoint, "--strict-exit")["campaign_digest"],
                             preview["proposed_digest"])
            report = root / "report"
            run(1, "campaign-impact-close", checkpoint, "--strict-exit", "--output", report)
            blocked = run(0, "campaign-impact-verify", expanded, checkpoint, report, "--strict-exit")
            self.assertFalse(blocked["recomputed_ready"])
            for n, row in enumerate(run(0, "campaign-findings", checkpoint)["findings"]):
                next_state = root / f"reviewed-{n}"
                decision = write("decision", {"finding_id": row["id"], "reviewer": "owner",
                                               "disposition": "accept", "rationale": "Reviewed", "previous": None})
                run(0, "campaign-review", checkpoint, decision, "--output", next_state)
                checkpoint = next_state
            run(0, "campaign-impact-close", checkpoint, "--strict-exit", "--output", report)
            approved = run(0, "campaign-impact-verify", expanded, checkpoint, report, "--strict-exit")
            self.assertTrue(approved["recomputed_ready"])
            run(1, "campaign-impact-verify", ran, checkpoint, report, "--strict-exit")
            write("report", {"ready": True})
            run(1, "campaign-impact-verify", expanded, checkpoint, report, "--strict-exit")
