"""Critical fixture retention checks using offline release-approval examples."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from constitutional_agent_testbench import campaign as c
from constitutional_agent_testbench import continuity as ct
from constitutional_agent_testbench import revision
from constitutional_agent_testbench.workflow import WorkflowInputError

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def example(path):
    return json.loads((EXAMPLES / path).read_text(encoding="utf-8"))


def run(left, right, cohorts, name="campaign"):
    draft = c.create_campaign(left, right, {"campaign_id": name})
    for cohort, suite in cohorts.items():
        draft = c.enroll_campaign(draft, cohort, suite)
    pin = c.freeze_campaign(draft)
    state = pin
    for cohort in cohorts:
        state = c.run_campaign(state, cohort)
    return pin, state


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.old = example("release-approval/policy-before.json")
        self.new = example("release-approval/policy-after.json")
        self.challenge = example("definition-review/challenge-suite.json")
        self.controls = example("definition-review/initial-suite.json")
        self.source = run(self.old, self.new, {"release": self.challenge})
        self.request = {"anchors": [{"source_cohort": "release", "source_case": "conditional-status",
                                    "rule_id": "status-approved", "target_cohort": "critical"}]}
        self.bound = ct.contract(*self.source, self.request)

    def test_reversing_both_policies_is_invisible_to_count_but_breaks_critical_contract(self):
        target = run(self.new, self.old, {"critical": self.challenge})
        row = revision.study(*self.source, *target)["rules"][0]
        self.assertEqual(list(row["witness_counts"].values()), [2, 2, 2, 2])
        report = ct.audit(*self.source, *target, self.bound)
        self.assertFalse(report["retained"])
        detail = report["anchors"][0]
        self.assertEqual(detail["placement"], "present")
        self.assertEqual(detail["behavior_changes"], ["rule_reasons", "case_verdicts"])
        self.assertEqual(detail["expected"]["case_verdicts"], [False, True])
        self.assertEqual(detail["actual"]["case_verdicts"], [True, False])
        self.assertTrue(ct.verify(*self.source, *target, self.bound, report)["verified"])
        with self.assertRaises(WorkflowInputError):
            ct.restore(*self.source, *target, self.bound, report)

    def test_full_verdict_drift_despite_same_rule_reason_direction(self):
        masked = deepcopy(self.new)
        masked["rules"].append({"rule_id":"extra", "kind":"required_field","path":"hold"})
        target = run(self.old, masked, {"critical": self.challenge})
        detail = ct.audit(*self.source, *target, self.bound)["anchors"][0]
        self.assertEqual(detail["behavior_changes"], ["case_verdicts"])
        self.assertEqual(detail["actual"]["case_verdicts"], [False, False])
        stable = run(self.old, self.old, {"critical": self.challenge})
        self.assertIn("no_current_obligation", ct.audit(*self.source, *stable, self.bound)["anchors"][0]["behavior_changes"])

    def test_fixture_rekey_preserves_identity_but_substitution_does_not(self):
        renamed = deepcopy(self.challenge)
        renamed["cases"][0]["case_id"] = "current-id"
        target = run(self.old, self.new, {"critical":renamed})
        report = ct.audit(*self.source, *target, self.bound)
        self.assertTrue(report["retained"])
        self.assertEqual(report["anchors"][0]["target_matches"], ["current-id"])
        self.assertEqual(ct.restore(*self.source, *target, self.bound, report), target[1])
        renamed["cases"][0]["response"]["summary"] = "different fixture with identical outcome"
        target = run(self.old, self.new, {"critical":renamed})
        report = ct.audit(*self.source, *target, self.bound)
        self.assertEqual(report["anchors"][0]["placement"], "missing")
        self.assertTrue(report["restore_ready"])
        self.assertNotIn("Synthetic release approval", json.dumps(report))

    def test_conflicting_expectations_block_repair_even_with_matching_duplicate(self):
        altered = deepcopy(self.challenge)
        altered["cases"][0]["expected_rules"] = {}
        target = run(self.old, self.new, {"critical": altered})
        report = ct.audit(*self.source, *target, self.bound)
        self.assertEqual(report["anchors"][0]["placement"], "different_expectations")
        altered["cases"].append(dict(self.challenge["cases"][0],case_id="matching"))
        target = run(self.old, self.new, {"critical":altered})
        report = ct.audit(*self.source, *target, self.bound)
        self.assertEqual(report["anchors"][0]["placement"], "conflicting_expectations")
        self.assertFalse(report["restore_ready"])
        with self.assertRaises(WorkflowInputError):
            ct.restore(*self.source, *target, self.bound, report)

    def test_repair_existing_and_missing_cohorts_preserves_unrelated_runs(self):
        controls = {"suite_version":"1.0","cases":[{k:v for k,v in case.items() if k!="expected_rules"}
                                                   for case in self.controls["cases"]]}
        for dest_exists in (True, False):
            cohorts = {"archive": self.challenge}
            if dest_exists:
                cohorts["critical"] = controls
            target = run(self.old, self.new, cohorts)
            row = c.campaign_findings(target[1])["findings"][0]
            reviewed = c.review_campaign(target[1], {"reviewer":"owner","disposition":"accept","rationale":"reviewed",
                                                      "finding_id":row["id"],"previous":None})
            initial = ct.audit(*self.source, *target, self.bound)
            with self.assertRaises(WorkflowInputError):
                ct.restore(*self.source, target[0], reviewed, self.bound, initial)
            report = ct.audit(*self.source, target[0], reviewed, self.bound)
            self.assertEqual(report["anchors"][0]["placement"], "outside_target")
            pin = ct.restore(*self.source, target[0], reviewed, self.bound, report)
            self.assertEqual(pin["runs"], {"archive":reviewed["runs"]["archive"]})
            self.assertFalse(pin["reviews"])
            self.assertTrue(reviewed["reviews"])
            self.assertEqual(pin["plan"]["cohorts"]["critical"]["suite_version"],"1.1")
            rerun = c.run_campaign(pin, "critical")
            self.assertTrue(ct.audit(*self.source, pin, rerun, self.bound)["retained"])
            self.assertEqual(ct.audit(*self.source, target[0], reviewed, self.bound), report)

    def test_untrusted_contract_and_audit_cannot_authorize_restore(self):
        target = run(self.old, self.new, {"critical": self.controls})
        for fake in ({}, dict(self.bound, previous_plan="0"*64)):
            with self.assertRaises(WorkflowInputError):
                ct.audit(*self.source, *target, fake)
        report = ct.audit(*self.source, *target, self.bound)
        forged = dict(report, retained=True)
        self.assertFalse(ct.verify(*self.source, *target, self.bound, forged)["verified"])
        with self.assertRaises(WorkflowInputError):
            ct.restore(*self.source, *target, self.bound, forged)
        with self.assertRaises(WorkflowInputError):
            ct.audit(self.source[0], target[1], *target, self.bound)

    def test_declared_source_is_genuine_and_selection_is_coherent(self):
        a = self.request["anchors"][0]
        for anchors in ([], [a,a], [dict(a,rule_id="queue-empty")], [dict(a,source_case="missing")],
                        [dict(a,target_cohort="../unsafe")], [a]*33):
            with self.assertRaises(WorkflowInputError):
                ct.contract(*self.source, {"anchors":anchors})
        source = run(self.old,self.new,{"release":self.controls})
        with self.assertRaises(WorkflowInputError):
            ct.contract(*source, {"anchors":[dict(a,source_case=self.controls["cases"][0]["case_id"])]})
        conflicting = deepcopy(self.challenge)
        conflicting["cases"].append(dict(conflicting["cases"][0], case_id="conflicting", expected_rules={}))
        source = run(self.old, self.new, {"release":conflicting})
        with self.assertRaises(WorkflowInputError):
            ct.contract(*source, {"anchors":[a,dict(a,source_case="conflicting")]})

    def test_repair_capacity_is_checked_before_promising_recovery(self):
        controls = deepcopy(self.controls)
        controls["cases"] = [dict(controls["cases"][0], case_id=f"c-{n}") for n in range(256)]
        target = run(self.old,self.new,{"critical":controls})
        report = ct.audit(*self.source,*target,self.bound)
        self.assertTrue(report["fixture_only_gaps"])
        self.assertFalse(report["restore_ready"])
        self.assertEqual(report["restore_error"]["code"], "INVALID_SUITE")
        with self.assertRaises(WorkflowInputError):
            ct.restore(*self.source,*target,self.bound,report)

    def test_added_removed_rules_and_shared_fixture_repair(self):
        renamed = deepcopy(self.old)
        renamed["rules"][1]["rule_id"] = "renamed-status"
        old = run(self.old,renamed,{"release":self.challenge})
        a = self.request["anchors"][0]
        bound = ct.contract(*old,{"anchors":[a,dict(a,rule_id="renamed-status")]})
        self.assertEqual([row["observed"]["rule_reasons"] for row in bound["anchors"]],
                         [["VALUE_NOT_ALLOWED",None],[None,"VALUE_NOT_ALLOWED"]])
        dest = run(self.old,renamed,{"elsewhere":self.controls})
        report = ct.audit(*old,*dest,bound)
        expanded = ct.restore(*old,*dest,bound,report)
        self.assertEqual(len(expanded["plan"]["cohorts"]["critical"]["cases"]),1)

    def test_independent_membership_oracle_on_current_policy_pair(self):
        case = self.challenge["cases"][0]
        status = case["response"]["status"]
        for baseline_accepts in (False, True):
            for candidate_accepts in (False, True):
                for extra_denial in (False, True):
                    policies = []
                    for accepted in (baseline_accepts, candidate_accepts):
                        policy = deepcopy(self.old)
                        if accepted:
                            policy["rules"][1]["values"].append(status)
                        if extra_denial:
                            policy["rules"].append({"kind":"required_field","path":"manual_hold","rule_id":"needs-hold"})
                        policies.append(policy)
                    destination = run(*policies, {"critical":self.challenge})
                    report = ct.audit(*self.source, *destination, self.bound)
                    actual = report["anchors"][0]["actual"]
                    expected = [baseline_accepts, candidate_accepts]
                    self.assertEqual(actual["rule_reasons"], ["RULE_SATISFIED" if v else "VALUE_NOT_ALLOWED" for v in expected])
                    self.assertEqual(actual["case_verdicts"], [v and not extra_denial for v in expected])
                    self.assertEqual(report["retained"], not baseline_accepts and candidate_accepts and not extra_denial)

    def test_distinct_valid_selections_have_different_external_contract_fingerprints(self):
        p = deepcopy(self.request)
        p["anchors"][0]["source_case"] = "conditional-status-with-queue"
        alternate = ct.contract(*self.source, p)
        target = run(self.old, self.new, {"critical": self.challenge})
        for selected in (self.bound, alternate):
            self.assertTrue(ct.audit(*self.source, *target, selected)["retained"])
        def fingerprint(value):
            return hashlib.sha256(json.dumps(value).encode()).hexdigest()

        self.assertNotEqual(fingerprint(self.bound), fingerprint(alternate))

    def test_legacy_suite_repair_and_deterministic_id_collision(self):
        legacy = {"suite_version":"1.0","cases":[{k:v for k,v in row.items() if k!="expected_rules"}
                                                 for row in self.challenge["cases"]]}
        source = run(self.old,self.new,{"release":legacy})
        binding = ct.contract(*source,self.request)
        controls = {"suite_version":"1.0","cases":[{k:v for k,v in row.items() if k!="expected_rules"}
                                                   for row in self.controls["cases"]]}
        target = run(self.old,self.new,{"critical":controls})
        report = ct.audit(*source,*target,binding)
        state = ct.restore(*source,*target,binding,report)
        added = state["plan"]["cohorts"]["critical"]
        self.assertEqual(added["suite_version"],"1.0")
        controls["cases"][0]["case_id"] = added["cases"][-1]["case_id"]
        target = run(self.old,self.new,{"critical":controls})
        report = ct.audit(*source,*target,binding)
        self.assertEqual(report["restore_error"]["message"],"Recovery case ID already occupied.")
        self.assertFalse(report["restore_ready"])

    def test_cli_acceptance_falsifier_atomic_failure_and_verified_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def put(name,obj):
                p = root/name
                p.write_text(json.dumps(obj),encoding="utf-8")
                return p

            def cmd(code,*args):
                p=subprocess.run([sys.executable,"-m","constitutional_agent_testbench",*map(str,args)],
                                 capture_output=True,text=True,check=False)
                self.assertEqual(p.returncode,code,p.stderr)
                return json.loads(p.stderr if code==2 else p.stdout)
            src = [put("sp",self.source[0]),put("sr",self.source[1])]
            request=put("req",self.request)
            binding=root/"contract"
            cmd(0,"continuity-contract",*src,request,"--output",binding)
            for reversed_pair in (True,False):
                target = run(self.new,self.old,{"critical":self.challenge}) if reversed_pair else run(
                    self.old,self.new,{"critical":self.controls})
                dst = [put("tp",target[0]),put("tr",target[1])]
                report=root/"audit"
                cmd(1,"continuity-audit",*src,*dst,binding,"--strict-exit","--output",report)
                reread=cmd(0,"continuity-verify",*src,*dst,binding,report,"--strict-exit")
                self.assertFalse(reread["recomputed_retained"])
                state=root/"expanded"
                cmd(2,"continuity-restore",*src,*dst,binding,report,"--output",dst[-1])
                if reversed_pair:
                    cmd(2,"continuity-restore",*src,*dst,binding,report,"--output",state)
                    self.assertFalse(state.exists())
                else:
                    cmd(0,"continuity-restore",*src,*dst,binding,report,"--output",state)
                    ran=root/"rerun"
                    cmd(0,"campaign-run",state,put("name","critical"),"--output",ran)
                    self.assertTrue(cmd(0,"continuity-audit",*src,state,ran,binding,"--strict-exit")["retained"])
                put("audit",dict(retained=True))
                cmd(1,"continuity-verify",*src,*dst,binding,report,"--strict-exit")
