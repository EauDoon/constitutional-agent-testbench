"""Pinned cross-corpus studies, bounded plans and recovery with legacy suites."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from constitutional_agent_testbench import campaign as c
from constitutional_agent_testbench import impact, revision as r
from constitutional_agent_testbench.workflow import WorkflowInputError


def pair(*extras):
    old = {"schema_version": "1.0", "policy_id": "baseline",
           "rules": [{"rule_id": "eligible", "kind": "one_of", "path": "value", "values": ["neutral"]}]}
    new = deepcopy(old)
    new["policy_id"] = "updated"
    new["rules"][0]["values"] += ["unseen", *extras]
    return old, new


def suite(*values):
    return {"suite_version": "1.0", "cases": [
        {"case_id": f"case-{n:02d}", "expected_passed": False, "response": {"value": value}}
        for n, value in enumerate(values)]}


def run(pairing, suites, identity):
    state = c.create_campaign(*pairing, {"campaign_id": identity})
    for name, corpus in suites.items():
        state = c.enroll_campaign(state, name, corpus)
    pin = c.freeze_campaign(state)
    result = pin
    for name in suites:
        result = c.run_campaign(result, name)
    return pin, result


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.previous = run(pair("a"), {"archive": suite("a", "b")}, "old")
        self.current = run(pair("b"), {"live": suite("c")}, "new")
        self.inputs = (*self.previous, *self.current)
        self.request = {"rules": ["eligible"], "cohort": "recovered"}

    def test_all_sixteen_observed_coverage_patterns(self):
        transitions = {(True, True): "either_change", (True, False): "corpus_only",
                       (False, True): "policy_only", (False, False): "combined"}
        for bits in product((False, True), repeat=4):
            a, b, c_, d = bits
            old = pair(*(x for x, enabled in zip(("a", "b"), (a, b)) if enabled))
            new = pair(*(x for x, enabled in zip(("a", "b"), (c_, d)) if enabled))
            args = (*run(old, {"old": suite("a")}, "A"), *run(new, {"new": suite("b")}, "B"))
            report = r.study(*args)
            row = report["rules"][0]
            self.assertEqual(list(row["witness_counts"].values()), list(map(int, bits)))
            expected = ("stable" if a == b == c_ == d else "offsetting") if a == d else transitions[b != a, c_ != a]
            self.assertEqual(row["contrast"], expected)
            self.assertEqual(report["no_witness_loss"], not (a and not d))
            self.assertEqual([bool(ref) for ref in row["first_witness"].values()], list(bits))

    def test_new_and_retired_obligations(self):
        baseline, _ = pair()
        same = run((baseline, baseline), {"same": suite("a")}, "unchanged")
        added = r.study(*same, *self.current)
        self.assertEqual(added["rules"][0]["contrast"], "new_obligation")
        self.assertTrue(added["no_witness_loss"])
        self.assertEqual(added["current_gaps"], ["eligible"])
        self.assertEqual(r.study(*self.previous, *same)["rules"][0]["contrast"], "retired_obligation")

    def test_independent_scope_replay_and_redaction(self):
        study = r.study(*self.inputs)
        self.assertTrue(r.verify_study(*self.inputs, study)["verified"])
        forged = deepcopy(study)
        forged["rules"][0]["witness_counts"]["previous_on_current"] = True
        self.assertFalse(r.verify_study(*self.inputs, forged)["verified"])
        self.assertNotIn('"response"', json.dumps(study))
        self.assertNotIn('"values"', json.dumps(study))
        for inputs in ((self.current[0], self.previous[1], *self.current),
                       (self.previous[0], self.previous[0], *self.current)):
            with self.assertRaises(WorkflowInputError):
                r.study(*inputs)
        fake = deepcopy(self.current[1])
        fake["runs"]["live"] = "0" * 64
        with self.assertRaises(WorkflowInputError):
            r.study(*self.previous, self.current[0], fake)

    def test_plan_apply_and_replay_with_legacy_input(self):
        plan = r.plan_recovery(*self.inputs, self.request)
        self.assertTrue(plan["ready"])
        choice = plan["selection"][0]
        self.assertEqual(choice["source_case"], "case-01")  # only b distinguishes the current pair
        self.assertNotIn('"response"', json.dumps(plan))
        expanded = r.apply_recovery(*self.inputs, plan)
        self.assertEqual(expanded["plan_digest"], plan["proposed_plan"])
        copied = expanded["plan"]["cohorts"]["recovered"]["cases"][0]
        self.assertEqual(copied["case_id"], choice["target_case"])
        self.assertEqual(copied["response"], {"value": "b"})
        self.assertFalse(copied["expected_passed"])
        self.assertEqual(self.current[1]["plan"]["cohorts"].keys(), {"live"})
        self.assertEqual(expanded["runs"], self.current[1]["runs"])
        updated = c.run_campaign(expanded, "recovered")
        self.assertTrue(impact.campaign_impact(updated)["covered"])
        self.assertFalse(impact.close_impact(updated)["ready"])
        self.assertTrue(r.study(*self.previous, expanded, updated)["no_witness_loss"])
        self.assertEqual(expanded, r.apply_recovery(*self.inputs, plan))
        wrong = deepcopy(plan)
        wrong["selection"][0]["source_case"] = "case-00"
        with self.assertRaises(WorkflowInputError):
            r.apply_recovery(*self.inputs, wrong)
        with self.assertRaises(WorkflowInputError):
            r.apply_recovery(*self.inputs, {})

    def test_wrong_request_and_unrecoverable_gap(self):
        for request in ({}, {"rules": ["eligible"], "cohort": "live"}, {"rules": [], "cohort": "x"},
                        {"rules": ["eligible", "eligible"], "cohort": "x"}, {"rules": ["missing"], "cohort": "x"}):
            with self.assertRaises(WorkflowInputError):
                r.plan_recovery(*self.inputs, request)
        no_source = run(pair("b"), {"q": suite("a")}, "empty-evidence")
        pending = r.plan_recovery(*no_source, *self.current, self.request)
        self.assertFalse(pending["ready"])
        self.assertIsNone(pending["proposed_plan"])
        self.assertEqual(pending["unrecoverable"], ["eligible"])
        with self.assertRaises(WorkflowInputError):
            r.apply_recovery(*no_source, *self.current, pending)

    def test_recovery_scans_beyond_sample_for_joint_rule_witness(self):
        before, after = pair("a")
        for policy in (before, after):
            policy["rules"].append(dict(policy["rules"][0], rule_id="also", path="second"))
        archive = suite(*(["a"] * 12))
        archive["cases"][-1]["response"]["second"] = "a"
        old = run((before, after), {"a": archive, "b": deepcopy(archive)}, "archive")
        new = run((before, after), {"current": suite("none")}, "current")
        request = {"rules": ["eligible", "also"], "cohort": "recover"}
        plan = r.plan_recovery(*old, *new, request)
        self.assertEqual(len(plan["selection"]), 1)
        chosen = plan["selection"][0]
        self.assertEqual((chosen["source_cohort"], chosen["source_case"], chosen["covers"]),
                         ("a", "case-11", ["also", "eligible"]))

    def test_stale_review_branch_refuses_recovery(self):
        # A fixed failure on an unrelated expectation can be reviewed without changing the plan.
        mismatched = suite("c")
        mismatched["cases"][0]["expected_passed"] = True
        pin, ran = run(pair("b"), {"live": mismatched}, "new")
        plan = r.plan_recovery(*self.previous, pin, ran, self.request)
        row = c.campaign_findings(ran)["findings"][0]
        reviewed = c.review_campaign(ran, {"finding_id": row["id"], "reviewer": "release-owner",
                  "disposition": "accept", "rationale": "Recorded for this scope", "previous": None})
        with self.assertRaises(WorkflowInputError):
            r.apply_recovery(*self.previous, pin, reviewed, plan)
        updated = r.plan_recovery(*self.previous, pin, reviewed, self.request)
        self.assertFalse(r.apply_recovery(*self.previous, pin, reviewed, updated)["reviews"])
        self.assertTrue(reviewed["reviews"])

    def test_cross_cell_budget_is_checked_independently(self):
        before, after = pair()
        for p in (before, after):
            p["rules"] = [dict(p["rules"][0], rule_id=f"r{n}") for n in range(256)]
        wide = run((before, after), {"single": suite("a")}, "wide")
        many = run(pair(), {"large": suite(*(["a"] * 17))}, "many")
        with self.assertRaisesRegex(WorkflowInputError, "Cross-revision cell"):
            r.study(*wide, *many)

    def test_cli_study_replay_recovery_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = []
            for n, obj in enumerate(self.inputs):
                path = root / f"pin-state-{n}.json"
                path.write_text(json.dumps(obj), encoding="utf-8")
                files.append(path)
            request, report, proposal, expanded = (root / n for n in ("request", "report", "proposal", "expanded"))
            request.write_text(json.dumps(self.request), encoding="utf-8")

            def cli(expected, name, *args):
                p = subprocess.run([sys.executable, "-m", "constitutional_agent_testbench", name, *map(str,args)],
                                   capture_output=True, text=True, check=False)
                self.assertEqual(p.returncode, expected, p.stderr)
                return json.loads(p.stderr if expected == 2 else p.stdout)

            cli(1, "revision-study", *files, "--strict-exit", "--output", report)
            cli(0, "revision-verify", *files, report, "--strict-exit")
            cli(0, "revision-plan", *files, request, "--strict-exit", "--output", proposal)
            cli(2, "revision-apply", *files, proposal, "--output", files[-1])
            cli(0, "revision-apply", *files, proposal, "--output", expanded)
            name = root / "name"
            name.write_text('"recovered"', encoding="utf-8")
            resumed = root / "resumed"
            cli(0, "campaign-run", expanded, name, "--output", resumed)
            cli(0, "revision-study", *files[:2], expanded, resumed, "--strict-exit")
            cli(1, "revision-study", *files, "--strict-exit")
            report.write_text('{"no_witness_loss":true}', encoding="utf-8")
            cli(1, "revision-verify", *files, report, "--strict-exit")
