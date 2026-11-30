"""Offline campaign operator workflow, trust boundaries and recovery contracts."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from constitutional_agent_testbench import campaign as c
from constitutional_agent_testbench.cli import main
from constitutional_agent_testbench.workflow import WorkflowInputError


FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "release-approval"


def fixture(name):
    return json.loads((FIXTURES / (name + ".json")).read_text(encoding="utf-8"))


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.before, self.after = fixture("policy-before"), fixture("policy-after")
        self.suite = fixture("suite-before")
        self.draft = c.create_campaign(self.before, self.after, {"campaign_id": "november"})
        self.enrolled = c.enroll_campaign(self.draft, "primary", self.suite)
        self.plan = c.freeze_campaign(self.enrolled)
        self.run = c.run_campaign(self.plan, "primary")
        self.rows = c.campaign_findings(self.run)["findings"]
        self.decision = dict(finding_id=self.rows[0]["id"], reviewer="lee", disposition="accept",
                             rationale="Expected migration documented.", previous=None)

    def test_freeze_and_rerun(self):
        self.assertEqual(self.run, c.run_campaign(self.run, "primary"))
        self.assertEqual(c.campaign_findings(self.plan)["pending_cohorts"], ["primary"])
        self.assertEqual(self.draft["plan"]["cohorts"], {})
        self.assertIsNone(self.enrolled["plan_digest"])
        with self.assertRaises(WorkflowInputError):
            c.enroll_campaign(self.enrolled, "primary", self.suite)
        with self.assertRaises(WorkflowInputError):
            c.freeze_campaign(self.draft)
        with self.assertRaises(WorkflowInputError):
            c.enroll_campaign(self.plan, "extra", self.suite)
        with self.assertRaises(WorkflowInputError):
            c.run_campaign(self.plan, "absent")
        with self.assertRaises(WorkflowInputError):
            c.run_campaign(self.enrolled, "primary")

    def test_assertion_only_regression_is_reviewable_and_value_free(self):
        row = next(row for row in self.rows if row["case_id"] == "conditional-status-with-queue")
        self.assertEqual(row["baseline_passed"], row["candidate_passed"])
        self.assertIn("regression", row["kinds"])
        self.assertEqual(row["assertion_mismatches"], ["status-approved"])
        self.assertNotIn("synthetic-deploy", json.dumps(self.rows))
        self.assertFalse(c.close_campaign(self.run)["ready"])
        self.assertFalse(c.close_campaign(self.plan)["ready"])

    def test_review_retry_supersession_merge_and_replay(self):
        blocked = dict(self.decision, disposition="block")
        state = c.review_campaign(self.run, blocked)
        negative = c.close_campaign(state)
        self.assertEqual(negative["blockers"]["blocked_findings"], [blocked["finding_id"]])
        self.assertEqual(c.review_campaign(state, blocked), state)
        self.assertTrue(c.verify_campaign(self.plan, state, negative)["verified"])
        with self.assertRaises(WorkflowInputError):
            c.review_campaign(state, self.decision)
        accepted = c.review_campaign(state, dict(self.decision, previous=negative["reviews"][0]["last_digest"]))
        self.assertEqual(c.join_campaign(state, accepted), accepted)
        self.assertEqual(c.join_campaign(accepted, state), accepted)
        with self.assertRaises(WorkflowInputError):
            c.join_campaign(state, c.review_campaign(self.run, self.decision))
        for row in self.rows[1:]:
            accepted = c.review_campaign(accepted, dict(self.decision, finding_id=row["id"]))
        closeout = c.close_campaign(accepted)
        self.assertTrue(closeout["ready"])
        self.assertTrue(c.verify_campaign(self.plan, accepted, closeout)["verified"])
        self.assertFalse(c.verify_campaign(self.plan, accepted, dict(closeout, ready=False))["verified"])

    def test_independent_runs_and_external_plan_anchor(self):
        expanded = c.freeze_campaign(c.enroll_campaign(self.enrolled, "secondary", self.suite))
        left = c.run_campaign(expanded, "primary")
        right = c.run_campaign(expanded, "secondary")
        joined = c.join_campaign(left, right)
        self.assertEqual(c.join_campaign(right, left), joined)
        self.assertEqual(c.campaign_findings(joined)["pending_cohorts"], [])
        self.assertEqual(len(c.campaign_findings(joined)["findings"]), 2 * len(self.rows))
        self.assertFalse(c.verify_campaign(self.plan, joined, c.close_campaign(joined))["verified"])
        with self.assertRaises(WorkflowInputError):
            c.join_campaign(self.run, joined)
        with self.assertRaises(WorkflowInputError):
            c.review_campaign(joined, self.decision)

    def test_fabricated_evidence_and_reviews(self):
        forged = deepcopy(self.run)
        forged["runs"]["primary"] = "0" * 64
        for op in (lambda: c.run_campaign(forged, "primary"), lambda: c.close_campaign(forged),
                   lambda: c.join_campaign(self.run, forged)):
            with self.assertRaises(WorkflowInputError):
                op()
        changed = deepcopy(self.run)
        changed["plan"]["campaign_id"] = "altered"
        with self.assertRaises(WorkflowInputError):
            c.close_campaign(changed)
        hist = c.review_campaign(self.run, self.decision)
        hist["reviews"][self.decision["finding_id"]][0]["previous"] = "a" * 64
        with self.assertRaises(WorkflowInputError):
            c.close_campaign(hist)
        unknown = dict(self.decision, finding_id="1"*64)
        for decision in (dict(self.decision, rationale="  "), dict(self.decision, disposition="yes"),
                         dict(self.decision, reviewer="../case"), unknown):
            with self.assertRaises(WorkflowInputError):
                c.review_campaign(self.run, decision)
        with self.assertRaises(WorkflowInputError):
            c.close_campaign(dict(self.run, reviews={unknown["finding_id"]: [unknown]}))

    def test_invalid_artifacts_and_bounds(self):
        for mutated in (dict(self.draft, campaign_version=1), dict(self.draft, reviews=[]),
                        dict(self.draft, reviews={"bad": []}), dict(self.run, runs={"primary": True}),
                        dict(self.draft, plan=dict(self.draft["plan"], other=1)),
                        dict(self.draft, plan=dict(self.draft["plan"], cohorts={"../x": self.suite})),
                        dict(self.run, reviews={"a"*64: [self.decision]})):
            with self.assertRaises(WorkflowInputError):
                c.close_campaign(mutated)
        many = {"tiny-" + str(n): self.suite for n in range(17)}
        with self.assertRaises(WorkflowInputError):
            c.freeze_campaign(dict(self.draft, plan=dict(self.draft["plan"], cohorts=many)))
        wide = deepcopy(self.before)
        wide["rules"] = [dict(wide["rules"][0], rule_id=f"r{n}") for n in range(256)]
        heavy = c.create_campaign(wide, wide, {"campaign_id":"heavy"})
        heavy = c.enroll_campaign(heavy, "one", self.suite)
        with self.assertRaises(WorkflowInputError):
            c.enroll_campaign(heavy, "two", self.suite)

    def test_campaign_comparison_preserves_case_identity(self):
        clean = c.create_campaign(self.before, self.before, {"campaign_id":"stable"})
        clean = c.run_campaign(c.freeze_campaign(c.enroll_campaign(clean, "primary", self.suite)), "primary")
        count = len(self.rows)
        self.assertEqual(len(c.compare_campaigns(clean, self.run)["introduced"]), count)
        self.assertEqual(len(c.compare_campaigns(self.run, clean)["resolved"]), count)
        self.assertEqual(len(c.compare_campaigns(self.run, self.run)["recurring"]), count)
        changed = deepcopy(self.suite)
        changed["cases"][0]["response"]["summary"] = "replacement"
        changed["cases"][-1]["case_id"] = "new"
        alt = c.run_campaign(c.freeze_campaign(c.enroll_campaign(self.draft, "primary", changed)), "primary")
        comparison = c.compare_campaigns(self.run, alt)
        self.assertEqual([r["case_id"] for r in comparison["added_cases"]], ["new"])
        self.assertEqual([r["case_id"] for r in comparison["removed_cases"]], ["missing-all"])
        self.assertEqual([r["case_id"] for r in comparison["replaced_cases"]], ["approved"])
        with self.assertRaises(WorkflowInputError):
            c.compare_campaigns(self.plan, self.run)

    def test_persistent_mismatch_recovery_and_newly_failing(self):
        reverse = c.create_campaign(self.after, self.before, {"campaign_id":"revert"})
        state = c.run_campaign(c.freeze_campaign(c.enroll_campaign(reverse, "primary", self.suite)), "primary")
        inverse = c.campaign_findings(state)["findings"]
        self.assertTrue(any("recovery" in r["kinds"] and "newly_failing" in r["kinds"] for r in inverse))
        self.assertTrue(c.compare_campaigns(self.run, state)["changed"])
        bad = deepcopy(self.suite)
        bad["cases"][0]["expected_passed"] = False
        state = c.run_campaign(c.freeze_campaign(c.enroll_campaign(self.draft, "primary", bad)), "primary")
        self.assertTrue(any("persistent_mismatch" in r["kinds"] for r in c.campaign_findings(state)["findings"]))

    def test_cli_atomic_export_gate_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, value in {"plan":self.plan, "cohort":"primary"}.items():
                (root/name).write_text(json.dumps(value), encoding="utf-8")
            def cli(code, *args):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(main(list(map(str, args))), code, err.getvalue())
                return json.loads((err if code == 2 else out).getvalue())
            cli(2, "campaign-run", root/"plan", root/"cohort", "--output", root/"plan")
            self.assertEqual(json.loads((root/"plan").read_text()), self.plan)
            cli(0, "campaign-run", root/"plan", root/"cohort", "--output", root/"ran")
            cli(1, "campaign-close", root/"ran", "--strict-exit", "--output", root/"report")
            self.assertTrue(cli(0, "campaign-verify", root/"plan", root/"ran", root/"report", "--strict-exit")["verified"])
            (root/"report").write_text('{"ready":true}', encoding="utf-8")
            self.assertFalse(cli(1, "campaign-verify", root/"plan", root/"ran", root/"report", "--strict-exit")["verified"])
